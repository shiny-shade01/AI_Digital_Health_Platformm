def initialize_session(session):
    session["chat_mode"] = None
    session["chat_step"] = 0
    session["chat_data"] = {}
    return session


def detect_intent(message):
    message = message.lower()

    if "heart" in message:
        return "heart"
    if "diabetes" in message:
        return "diabetes"

    return "general"


def get_question(feature):
    readable = feature.replace("_", " ").capitalize()
    return f"Please enter your {readable}."


def validate_numeric(value):
    try:
        return float(value), None
    except:
        return None, "Please enter a valid numeric value."