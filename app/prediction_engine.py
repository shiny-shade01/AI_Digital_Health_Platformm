import os
import joblib
import numpy as np

# =====================================================
# PATH SETUP
# =====================================================

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MODELS_DIR = os.path.join(BASE_DIR, "models")


# =====================================================
# SAFE LOADER
# =====================================================

def load_file(name):
    path = os.path.join(MODELS_DIR, name)
    if not os.path.exists(path):
        print(f"[WARNING] Missing model file: {name}")
        return None
    return joblib.load(path)


# =====================================================
# LOAD MODELS
# =====================================================

heart_model = load_file("heart_model.pkl")
heart_features = load_file("heart_features.pkl") or []
heart_encoders = load_file("heart_encoders.pkl") or {}

diabetes_model = load_file("diabetes_model.pkl")
diabetes_features = load_file("diabetes_features.pkl") or []


# =====================================================
# HELPER FUNCTIONS
# =====================================================

def clamp_probability(prob):
    """Ensure probability stays between 0 and 1"""
    return max(0.0, min(1.0, prob))


def risk_level(prob):
    if prob >= 0.75:
        return "High"
    elif prob >= 0.40:
        return "Moderate"
    else:
        return "Low"


def health_index(prob):
    # Higher disease probability = lower health score
    score = (1 - prob) * 100
    return round(max(0, min(100, score)), 2)


def confidence_label(prob):
    if prob >= 0.90 or prob <= 0.10:
        return "Very High"
    elif prob >= 0.75 or prob <= 0.25:
        return "High"
    else:
        return "Moderate"


# =====================================================
# GENERIC SAFE PREDICTION
# =====================================================

def run_prediction(model, features, encoders, data, disease_name):

    if model is None:
        return {"error": f"{disease_name} model not available"}

    if not features:
        return {"error": f"{disease_name} feature configuration missing"}

    processed = []

    for feature in features:

        if feature not in data:
            return {"error": f"Missing field: {feature}"}

        value = data[feature]

        # Boolean handling
        if value == "True":
            value = 1
        elif value == "False":
            value = 0

        # Categorical encoding
        if encoders and feature in encoders:
            try:
                value = encoders[feature].transform([value])[0]
            except Exception:
                return {"error": f"Invalid value for {feature}"}

        # Numeric enforcement
        try:
            value = float(value)
        except Exception:
            return {"error": f"{feature} must be numeric"}

        processed.append(value)

    try:
        input_array = np.array(processed).reshape(1, -1)
    except Exception:
        return {"error": "Invalid input format"}

    # Safe probability extraction
    try:
        if hasattr(model, "predict_proba"):
            probability = float(model.predict_proba(input_array)[0][1])
        else:
            prediction = float(model.predict(input_array)[0])
            probability = prediction
    except Exception:
        return {"error": "Model prediction failed"}

    probability = clamp_probability(probability)

    return {
        "disease": disease_name,
        "probability_percent": round(probability * 100, 2),
        "risk": risk_level(probability),
        "health_index": health_index(probability),
        "confidence": confidence_label(probability),
        "model_version": "v1.0"
    }


# =====================================================
# WRAPPERS
# =====================================================

def predict_heart(data):
    return run_prediction(
        heart_model,
        heart_features,
        heart_encoders,
        data,
        "Heart Disease"
    )


def predict_diabetes(data):
    return run_prediction(
        diabetes_model,
        diabetes_features,
        None,
        data,
        "Diabetes"
    )