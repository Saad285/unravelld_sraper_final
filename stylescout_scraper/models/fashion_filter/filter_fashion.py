"""
Module 13: Fashion Filter (OpenAI Knowledge Distillation + Ensemble)
======================================================================
ZERO hardcoded category lists. Uses the Gold Standard dataset generated
by GPT-4o-mini to train a high-accuracy ensemble model locally.
"""

import os
import logging
import pandas as pd
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.ensemble import RandomForestClassifier, VotingClassifier
from sklearn.calibration import CalibratedClassifierCV
from sklearn.pipeline import FeatureUnion
from sklearn.model_selection import (
    train_test_split, StratifiedKFold, cross_val_score
)
from sklearn.metrics import classification_report, accuracy_score
import warnings
warnings.filterwarnings('ignore')

logger = logging.getLogger("stylescout.fashion_filter")


class FashionFilterML:
    """Max-accuracy OpenAI-distilled fashion filter. Zero hardcoded categories."""

    GOLD_LABELS_FILE = "output/openai_gold_labels.csv"
    TEST_SIZE = 0.2

    def __init__(self):
        self.features = FeatureUnion([
            ('word_tfidf', TfidfVectorizer(
                max_features=8000, ngram_range=(1, 3),
                stop_words='english', analyzer='word'
            )),
            ('char_tfidf', TfidfVectorizer(
                max_features=4000, ngram_range=(2, 5),
                analyzer='char_wb'
            )),
        ])

        self.ensemble = VotingClassifier(
            estimators=[
                ('lr', LogisticRegression(max_iter=2000, C=5.0, solver='lbfgs')),
                ('svm', CalibratedClassifierCV(LinearSVC(
                    C=1.0, class_weight='balanced', dual=False, max_iter=5000
                ))),
                ('rf', RandomForestClassifier(
                    n_estimators=200, max_depth=None, class_weight='balanced',
                    random_state=42, n_jobs=-1
                )),
            ],
            voting='soft'
        )

    # ------------------------------------------------------------------
    def _build_feature_text(self, df: pd.DataFrame) -> pd.Series:
        if 'category_tags' in df.columns:
            tags_str = df['category_tags'].apply(
                lambda x: ' '.join(x) if isinstance(x, list) else str(x) if pd.notna(x) else ''
            )
        else:
            tags_str = pd.Series('', index=df.index)

        return (
            df.get('raw_title', pd.Series('', index=df.index)).fillna('').astype(str) + ' ' +
            df.get('description', pd.Series('', index=df.index)).fillna('').astype(str) + ' ' +
            tags_str.fillna('').astype(str)
        ).str.lower()

    # ------------------------------------------------------------------
    def filter_items(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        X_text_full = self._build_feature_text(df)

        if not os.path.exists(self.GOLD_LABELS_FILE):
            logger.error(f"Gold labels file not found: {self.GOLD_LABELS_FILE}")
            print(f"\n  ERROR: {self.GOLD_LABELS_FILE} is missing!")
            print("  Please run: python -m stylescout_scraper.models.fashion_classifier.generate_openai_labels")
            return df
            
        print(f"\n  Loading Gold Labels from {self.GOLD_LABELS_FILE}...")
        gold_df = pd.read_csv(self.GOLD_LABELS_FILE)
        
        # Build features for the training set
        X_train_text = self._build_feature_text(gold_df).tolist()
        y_train_labels = gold_df['is_fashion_label'].tolist()

        # Train/Test Split on Gold Data
        X_train, X_test, y_train, y_test = train_test_split(
            X_train_text, y_train_labels,
            test_size=self.TEST_SIZE, random_state=42, stratify=y_train_labels
        )

        print(f"\n  === Fashion Filter - OpenAI Distillation Pipeline ===")
        print(f"  Total Gold-labeled: {len(X_train_text)}")
        print(f"  Training set:       {len(X_train)}")
        print(f"  Test set:           {len(X_test)}")

        # Feature extraction
        X_train_feat = self.features.fit_transform(X_train)
        X_test_feat = self.features.transform(X_test)

        print("\n  Training Ensemble (LogisticRegression + SVM + RandomForest)...")
        self.ensemble.fit(X_train_feat, y_train)

        # Evaluate
        y_pred = self.ensemble.predict(X_test_feat)
        acc = accuracy_score(y_test, y_pred)

        print(f"\n  *** TEST ACCURACY: {acc * 100:.2f}% ***")
        print(f"\n{classification_report(y_test, y_pred, zero_division=0)}")

        # Cross-Validation
        print("  Running 5-Fold Stratified Cross-Validation...")
        X_all_feat = self.features.fit_transform(X_train_text)
        cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
        cv_scores = cross_val_score(self.ensemble, X_all_feat, y_train_labels, cv=cv, scoring='accuracy')
        print(f"  CV Accuracy: {cv_scores.mean()*100:.2f}% (+/- {cv_scores.std()*100:.2f}%)")

        # Retrain on full gold data
        print("\n  Retraining on full Gold dataset for production inference...")
        self.ensemble.fit(X_all_feat, y_train_labels)

        # Predict ALL 125,754 items in chunks to prevent ArrayMemoryError
        print(f"  Predicting fashion category for {len(df)} products in chunks...")
        chunk_size = 5000
        preds = []
        text_list = X_text_full.tolist()
        for i in range(0, len(text_list), chunk_size):
            chunk = text_list[i:i + chunk_size]
            X_chunk_feat = self.features.transform(chunk)
            preds.extend(self.ensemble.predict(X_chunk_feat))
            
        df['is_fashion'] = preds

        fashion_df = df[df['is_fashion'] == 'Fashion'].copy()
        dropped = len(df) - len(fashion_df)

        print(f"\n  -> Kept {len(fashion_df)} fashion items, "
              f"dropped {dropped} non-fashion items")

        fashion_df.drop(columns=['is_fashion'], inplace=True)
        return fashion_df
