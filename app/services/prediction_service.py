import os
import joblib
import pandas as pd

# =====================================
# PATH SETUP
# =====================================

BASE_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "../../models")
)

# =====================================
# LOAD HEART MODEL
# =====================================

heart_model = joblib.load(os.path.join(BASE_DIR, "heart_model.pkl"))
heart_features = joblib.load(os.path.join(BASE_DIR, "heart_features.pkl"))

# If you still use encoders keep this,
# otherwise remove heart_encoders.pkl entirely.
try:
    heart_encoders = joblib.load(os.path.join(BASE_DIR, "heart_encoders.pkl"))
except:
    heart_encoders = {}

# =====================================
# LOAD DIABETES MODEL
# =====================================

diabetes_model = joblib.load(os.path.join(BASE_DIR, "diabetes_model.pkl"))
diabetes_features = joblib.load(os.path.join(BASE_DIR, "diabetes_features.pkl"))

# =====================================
# UTILITY
# =====================================

def calculate_risk(prob):
    if prob >= 0.75:
        return "High"
    elif prob >= 0.40:
        return "Moderate"
    else:
        return "Low"


# =====================================
# HEART PREDICTION
# =====================================

def predict_heart(form_data):

    try:
        df = pd.DataFrame([form_data])

        # Ensure correct order
        df = df[heart_features]

        # Convert to numeric safely
        for col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        # Encode if needed
        for col, encoder in heart_encoders.items():
            df[col] = encoder.transform(df[col])

        probability = heart_model.predict_proba(df)[0][1]

        return {
            "disease": "Heart Disease",
            "risk": calculate_risk(probability),
            "probability_percent": round(probability * 100, 2)
        }

    except Exception as e:
        return {"error": str(e)}


# =====================================
# DIABETES PREDICTION
# =====================================

def predict_diabetes(form_data):

    try:
        df = pd.DataFrame([form_data])

        df = df[diabetes_features]

        # Convert numeric safely
        for col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        probability = diabetes_model.predict_proba(df)[0][1]

        return {
            "disease": "Diabetes",
            "risk": calculate_risk(probability),
            "probability_percent": round(probability * 100, 2)
        }

    except Exception as e:
        return {"error": str(e)}