"""
Module 12: Gender Classifier (OpenAI Knowledge Distillation + Ensemble)
========================================================================
Zero hardcoded keywords. Uses the Gold Standard dataset generated
by GPT-4o-mini to train a high-accuracy ensemble model locally.
"""

import os
import logging
import pandas as pd
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.neural_network import MLPClassifier
from sklearn.ensemble import RandomForestClassifier, VotingClassifier
from sklearn.calibration import CalibratedClassifierCV
from sklearn.pipeline import FeatureUnion
from sklearn.model_selection import (
    train_test_split, StratifiedKFold, cross_val_score
)
from sklearn.metrics import classification_report, accuracy_score
import warnings
warnings.filterwarnings('ignore')

logger = logging.getLogger("stylescout.gender_ml")


class GenderClassifierML:
    """Max-accuracy OpenAI-distilled gender classifier."""

    GOLD_LABELS_FILE = "output/openai_gold_labels.csv"
    TEST_SIZE = 0.2

    def __init__(self):
        # Feature Engineering: Word n-grams + Character n-grams combined
        self.features = FeatureUnion([
            ('word_tfidf', TfidfVectorizer(
                max_features=10000, ngram_range=(1, 3),
                stop_words='english', analyzer='word'
            )),
            ('char_tfidf', TfidfVectorizer(
                max_features=5000, ngram_range=(2, 5),
                analyzer='char_wb'  # character n-grams at word boundaries
            )),
        ])

        # Ensemble of 4 diverse models → majority vote
        self.ensemble = VotingClassifier(
            estimators=[
                ('lr', LogisticRegression(max_iter=2000, C=5.0, solver='lbfgs')),
                ('svm', CalibratedClassifierCV(LinearSVC(
                    C=1.0, class_weight='balanced', dual=False, max_iter=5000
                ))),
                ('rf', RandomForestClassifier(
                    n_estimators=300, max_depth=None, class_weight='balanced',
                    random_state=42, n_jobs=-1
                ))
            ],
            voting='soft'  # probability-weighted voting for higher accuracy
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
    def assign_demographics(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        X_text_full = self._build_feature_text(df)

        if not os.path.exists(self.GOLD_LABELS_FILE):
            logger.error(f"Gold labels file not found: {self.GOLD_LABELS_FILE}")
            print(f"\n  ERROR: {self.GOLD_LABELS_FILE} is missing!")
            print("  Please run: python -m stylescout_scraper.models.fashion_classifier.generate_openai_labels")
            df['gender'] = 'Unknown'
            return df
            
        print(f"\n  Loading Gold Labels from {self.GOLD_LABELS_FILE}...")
        gold_df = pd.read_csv(self.GOLD_LABELS_FILE)
        
        # Build features for the training set
        X_train_text = self._build_feature_text(gold_df).tolist()
        y_train_labels = gold_df['gender_label'].tolist()

        # Filter unknowns from training
        valid = [(t, l) for t, l in zip(X_train_text, y_train_labels) if l != 'Unknown']
        if len(valid) < 100:
            print("  WARNING: Insufficient valid gender labels in Gold Dataset. Falling back.")
            df['gender'] = 'Unknown'
            return df

        valid_texts, valid_labels = zip(*valid)
        valid_texts, valid_labels = list(valid_texts), list(valid_labels)

        # Train/Test Split
        X_train, X_test, y_train, y_test = train_test_split(
            valid_texts, valid_labels,
            test_size=self.TEST_SIZE, random_state=42, stratify=valid_labels
        )

        print(f"\n  === Gender Classifier - OpenAI Distillation Pipeline ===")
        print(f"  Total Gold-labeled: {len(valid_texts)}")
        print(f"  Training set:       {len(X_train)}")
        print(f"  Test set:           {len(X_test)}")

        # Feature extraction
        X_train_feat = self.features.fit_transform(X_train)
        X_test_feat = self.features.transform(X_test)

        # Train ensemble
        print("\n  Training Ensemble (LogisticRegression + SVM + RandomForest)...")
        self.ensemble.fit(X_train_feat, y_train)

        # Evaluate on held-out test
        y_pred = self.ensemble.predict(X_test_feat)
        acc = accuracy_score(y_test, y_pred)

        print(f"\n  *** TEST ACCURACY: {acc * 100:.2f}% ***")
        print(f"\n{classification_report(y_test, y_pred, zero_division=0)}")

        # # Cross-Validation (5-Fold)
        # print("  Running 5-Fold Stratified Cross-Validation...")
        # X_all_feat = self.features.fit_transform(valid_texts)
        # cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
        # cv_scores = cross_val_score(self.ensemble, X_all_feat, valid_labels, cv=cv, scoring='accuracy')
        # print(f"  CV Accuracy: {cv_scores.mean()*100:.2f}% (+/- {cv_scores.std()*100:.2f}%)")

        # Retrain on full labeled data for production
        print("\n  Retraining on full Gold dataset for production inference...")
        X_all_feat = self.features.fit_transform(valid_texts)
        self.ensemble.fit(X_all_feat, valid_labels)

        # Predict all 125,754 products in chunks to prevent ArrayMemoryError
        print(f"  Predicting gender demographic for {len(df)} products in chunks...")
        chunk_size = 5000
        preds = []
        text_list = X_text_full.tolist()
        for i in range(0, len(text_list), chunk_size):
            chunk = text_list[i:i + chunk_size]
            X_chunk_feat = self.features.transform(chunk)
            preds.extend(self.ensemble.predict(X_chunk_feat))
            
        df['gender'] = preds

        gender_counts = df['gender'].value_counts()
        print(f"\n  Final Gender Distribution:")
        for g, c in gender_counts.items():
            print(f"    {g}: {c}")

        return df
