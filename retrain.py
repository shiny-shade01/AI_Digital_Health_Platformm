import pandas as pd
import joblib
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler

# Unified features
FEATURES = [
    "age",
    "sex",
    "bmi",
    "blood_pressure",
    "cholesterol",
    "glucose",
    "hypertension",
    "heart_disease_history",
    "smoking"
]

# Example: Train Heart Model
heart_df = pd.read_csv("data/heart.csv")

X = heart_df[FEATURES]
y = heart_df["target"]

scaler = StandardScaler()
X_scaled = scaler.fit_transform(X)

X_train, X_test, y_train, y_test = train_test_split(
    X_scaled, y, test_size=0.2, random_state=42
)

model = RandomForestClassifier(n_estimators=200)
model.fit(X_train, y_train)

print("Heart Accuracy:", model.score(X_test, y_test))

joblib.dump(model, "models/heart_model.pkl")
joblib.dump(scaler, "models/heart_scaler.pkl")
joblib.dump(FEATURES, "models/heart_features.pkl")