"""Notification texts. Rates and zone codes are left out on purpose."""

TITLE = "AutoAutoPark"

TEXTS: dict[str, dict[str, str]] = {
    "nl": {
        "start": "Wil je parkeren starten?",
        "stop": "Vergeet je parkeeractie niet te stoppen.",
        "never_failed": "Je locatie was niet bekend, dus deze plek kon niet worden "
        "overgeslagen.",
        "test": "Testmelding: AutoAutoPark kan je bereiken.",
        "practice": "Oefenrit",
        "open": "Open {provider}",
        "START_DECLINE": "Niet nodig",
        "START_NEVER": "Hier nooit meer vragen",
        "START_DONE": "Al gestart",
        "START_MUTE": "Vandaag niet meer",
        "STOP_DONE": "Al gestopt",
        "STOP_LATER": "Herinner mij later",
    },
    "en": {
        "start": "Do you want to start parking?",
        "stop": "Don't forget to stop your parking session.",
        "never_failed": "Your location was unknown, so this place could not be skipped.",
        "test": "Test notification: AutoAutoPark can reach you.",
        "practice": "Practice trip",
        "open": "Open {provider}",
        "START_DECLINE": "Not needed",
        "START_NEVER": "Never ask here again",
        "START_DONE": "Already started",
        "START_MUTE": "Not again today",
        "STOP_DONE": "Already stopped",
        "STOP_LATER": "Remind me later",
    },
}
