def suggest_doctor(disease):

    mapping = {
        "Heart Disease": "Cardiologist",
        "Diabetes": "Endocrinologist",
        "Stroke": "Neurologist"
    }

    return mapping.get(disease, "General Physician")