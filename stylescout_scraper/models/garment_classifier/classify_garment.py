"""
Module 14: VTON Garment Classifier (OpenAI Knowledge Distillation + Ensemble)
=============================================================================
Zero hardcoded keywords. Uses the Gold Standard dataset generated
by GPT-4o-mini to classify items into 'Top', 'Bottom', 'Full Suit', 
'Footwear', or 'Accessory' for Virtual Try-On integration.
"""

import os
import logging
import pandas as pd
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

logger = logging.getLogger("stylescout.garment_classifier")


class GarmentClassifierML:
    """Max-accuracy OpenAI-distilled VTON garment classifier."""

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
                    n_estimators=300, max_depth=None, class_weight='balanced',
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
    def assign_garment_type(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        X_text_full = self._build_feature_text(df)

        if not os.path.exists(self.GOLD_LABELS_FILE):
            logger.error(f"Gold labels file not found: {self.GOLD_LABELS_FILE}")
            print(f"\n  ERROR: {self.GOLD_LABELS_FILE} is missing!")
            df['garment_type'] = 'Unknown'
            return df
            
        print(f"\n  Loading Gold Labels from {self.GOLD_LABELS_FILE} for Garment Classification...")
        gold_df = pd.read_csv(self.GOLD_LABELS_FILE)
        
        X_train_text = self._build_feature_text(gold_df).tolist()
        
        # New column added in v2.0 labeling script
        if 'garment_label' not in gold_df.columns:
            print("  WARNING: garment_label not found in CSV. Please re-run the label generation.")
            df['garment_type'] = 'Unknown'
            return df

        y_train_labels = gold_df['garment_label'].tolist()

        valid = [(t, l) for t, l in zip(X_train_text, y_train_labels) if l != 'Unknown']
        if len(valid) < 100:
            print("  WARNING: Insufficient valid garment labels in Gold Dataset.")
            df['garment_type'] = 'Unknown'
            return df

        valid_texts, valid_labels = zip(*valid)
        valid_texts, valid_labels = list(valid_texts), list(valid_labels)

        # Train/Test Split
        X_train, X_test, y_train, y_test = train_test_split(
            valid_texts, valid_labels,
            test_size=self.TEST_SIZE, random_state=42, stratify=valid_labels
        )

        print(f"\n  === VTON Garment Classifier - OpenAI Distillation Pipeline ===")
        print(f"  Total Gold-labeled: {len(valid_texts)}")
        print(f"  Training set:       {len(X_train)}")
        print(f"  Test set:           {len(X_test)}")

        X_train_feat = self.features.fit_transform(X_train)
        X_test_feat = self.features.transform(X_test)

        # print("\n  Running 5-Fold Stratified Cross-Validation...")
        # cv_scores = cross_val_score(
        #     self.ensemble, X_train_feat, y_train, cv=StratifiedKFold(n_splits=5), n_jobs=-1
        # )
        # print(f"  CV Accuracy: {cv_scores.mean() * 100:.2f}% (+/- {cv_scores.std() * 100:.2f}%)")

        print("\n  Training Ensemble (LogisticRegression + SVM + RandomForest)...")
        self.ensemble.fit(X_train_feat, y_train)

        y_pred = self.ensemble.predict(X_test_feat)
        acc = accuracy_score(y_test, y_pred)

        print(f"\n  *** TEST ACCURACY: {acc * 100:.2f}% ***")
        print(f"\n{classification_report(y_test, y_pred, zero_division=0)}")

        # Retrain on full labeled data for production
        print("\n  Retraining on full Gold dataset for production inference...")
        X_all_feat = self.features.fit_transform(valid_texts)
        self.ensemble.fit(X_all_feat, valid_labels)

        # Predict all products in chunks to prevent ArrayMemoryError
        print(f"  Predicting garment type for {len(df)} products in chunks...")
        chunk_size = 5000
        preds = []
        text_list = X_text_full.tolist()
        for i in range(0, len(text_list), chunk_size):
            chunk = text_list[i:i + chunk_size]
            X_chunk_feat = self.features.transform(chunk)
            preds.extend(self.ensemble.predict(X_chunk_feat))
            
        df['garment_type'] = preds

        dist = df['garment_type'].value_counts()
        print(f"\n  Final Garment Type Distribution:")
        for g, c in dist.items():
            print(f"    {g}: {c}")

        return df
