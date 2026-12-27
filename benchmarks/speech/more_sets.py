"""The undo, cut-request and other-language recordings: macOS `say -o`, files only, never played.

  python benchmarks/speech/more_sets.py undo|cut|languages|phrases|task|close|commands|examples dev|test OUT     needs numpy

`dev` is what the word lists were written from. `test` was written down before
them, and is only for the last measurement: change nothing because of it.
"""

import concurrent.futures as cf
import json
import pathlib
import subprocess
import sys
import wave
import zlib

import numpy as np

DEV = [
    "Samantha",
    "Daniel (English (UK))",
    "Karen",
    "Moira",
    "Rishi (English (India))",
    "Aman",
    "Tessa",
    "Flo (English (US))",
    "Reed (English (UK))",
    "Grandpa (English (US))",
    "Tara",
    "Kathy",
    "Junior",
    "Fred",
    "Shelley (English (US))",
    "Sandy (English (UK))",
    "Eddy (English (UK))",
    "Rocko (English (US))",
]
TEST = [
    "Grandma (English (US))",
    "Grandma (English (UK))",
    "Ralph",
    "Flo (English (UK))",
    "Reed (English (US))",
    "Eddy (English (US))",
    "Rocko (English (UK))",
    "Sandy (English (US))",
    "Shelley (English (UK))",
    "Grandpa (English (UK))",
]
UNDO = ["Undo that", "Undo", "Undo it", "Undo the last one", "Undo everything", "Undo this"]
STOP = ["Stop", "Stop it", "Cancel", "Cancel that"]
# Things people say that sound like an undo: none of them may ever undo.
NOT_UNDO = [
    "I'll do that",
    "I'll do it",
    "I do",
    "I knew it",
    "Don't do that",
    "And do that",
    "Do that",
    "Do it",
    "Do the last one",
    "I'll do everything",
    "Do everything",
    "Open it",
    "Hide that",
    "Move that",
    "Send that",
    "Continue",
    "Go on",
    "Andrew",
    "And then",
    "On Monday",
    "I know that",
    "Add that",
    "Read it",
    "New note",
    "And you",
]
REQUESTS = {
    "dev": [
        "Open Safari",
        "Open PA, open my calendar",
        "Turn the volume down",
        "Scroll down",
        "Close this window",
        "Take a screenshot",
        "Open the downloads folder",
        "Create a folder called Invoices",
        "Move the file report to the desktop",
        "Search for flights to Chennai",
        "Set a timer for 25 minutes",
        "Remind me at 4:30 to call Priya",
        "Write an email to Michael about the budget",
        "Rename the file to budget 2026",
        "What's on my screen",
        "Turn on dark mode",
        "Send a message to Ashok",
        "Delete the third paragraph",
        "Open the settings and turn off Bluetooth",
        "Play the next song",
        "Reply that I will be ten minutes late",
        "Copy the second row into the new sheet",
    ],
    "test": [
        "Launch the calculator",
        "Make the text bigger",
        "Scroll to the bottom of the page",
        "Close all the tabs except this one",
        "Put the photos from yesterday in a new folder",
        "Find the cheapest train to Bangalore",
        "Wake me up at seven tomorrow morning",
        "Tell Maria that the meeting moved to Friday",
        "Drag the logo into the presentation",
        "Change the title to quarterly report",
        "Mute the sound",
        "Empty the shopping list",
        "Which app is using the most memory",
        "Share this document with the design team",
        "Turn off the wifi",
        "Remove the last two rows",
        "Pause the music",
        "Add milk and eggs to my groceries note",
        "Forward this email to the accountant",
        "Print two copies of the invoice",
        "Explain this error message",
        "Save the page as a PDF",
        "Look up the weather in Dublin",
        "Delete the old screenshots from my desktop",
    ],
}


# Longer ways to say it, to find one that is heard better than "undo". `not` are
# sentences that hold or sound like one of them: none may undo. The keys are let
# go early in some of them too ("Take it back | to the store").
PHRASES = {
    "undo": [
        "Undo that",
        "Undo everything",
        "Undo the last task",
        "Undo my last task",
        "Open PA, undo",
        "Open PA, undo that",
        "Take it back",
        "Take that back",
        "Put it back",
        "Put that back",
        "Put everything back",
        "Reverse that",
        "Reverse the last task",
        "Revert that",
        "Roll that back",
        "Roll back the last task",
    ],
    "dev": [
        "Take it back to the store",
        "Take that back to the office",
        "Put it back on the shelf",
        "Put that back in the folder",
        "Put everything back in the box",
        "Take a step back",
        "Take me back",
        "Take that bag",
        "Take the back road",
        "Bring it back",
        "Send it back",
        "Send that back to Maria",
        "Read it back",
        "Play that back",
        "Call me back",
        "Go back",
        "Pick it back up",
        "Put it in the bag",
        "Put that on the desk",
        "Reverse the list",
        "Reverse the last two rows",
        "Review that",
        "Rehearse that",
        "Convert that",
        "Forward that",
        "Roll that bag",
        "Scroll back",
        "Roll back the date to Monday",
        "Do the last task",
        "Add the last task",
        "Open the last task",
        "Open PA, do that",
        "Open PA, and then",
        "Open Panda",
    ],
    "test": [
        "Take it back to the library tomorrow",
        "Take that back upstairs",
        "Put it back in the archive",
        "Put that back where it was in the list",
        "Put everything back on the calendar",
        "Take a look back",
        "Take it black",
        "Take that pack",
        "Give it back",
        "Get back to that",
        "Mail it back",
        "Say that back to me",
        "Write her back",
        "Move it back",
        "Put it in the back",
        "Put that in the backlog",
        "Reverse the order",
        "Reverse that list of names",
        "Preserve that",
        "Refresh that",
        "Report that",
        "Rewind that",
        "Roll that back one page",
        "Step back",
        "Look at the last task",
        "And the last task",
        "Hide the last task",
        "Open PA, on Tuesday",
        "Open PA, go on",
        "Open PA, I do",
    ],
}


# One phrase for Mac and Windows. By then every English voice had been used, so
# the unseen ones are voices of other languages that read English; those in
# `test` had said nothing at all before.
TASK_VOICES = {
    "dev": DEV
    + [
        "Thomas",
        "Anna",
        "Alice",
        "Luciana",
        "Mónica (Spanish (Spain))",
        "Xander",
        "Paulina (Spanish (Mexico))",
        "Amélie",
    ]
    + ["Jacques", "Joana", "Ellen", "Alva", "Nora", "Lekha", "Soumya", "Daria", "Kanya"],
    "test": ["Sara", "Satu", "Zosia", "Zuzana", "Ioana", "Melina", "Milena", "Yelda", "Lesya", "Geeta", "Vani", "Piya"]
    + ["Carmit", "Linh", "Damayanti", "Amira", "Kyoko", "Yuna", "Tingting"],
}
TASK = {
    "undo": [
        "Reverse the last task",
        "Roll back the last task",
        "Undo the last task",
        "Reverse my last task",
        "Roll back my last task",
        "Reverse the last change",
        "Roll back the last change",
        "Undo the last change",
    ],
    "dev": [
        "Rehearse the last task",
        "Review the last task",
        "Repeat the last task",
        "Reverse the last word",
        "Reverse the last two photos",
        "Roll back the last update of the app",
        "Roll the last tape",
        "Read back the last task",
        "Resume the last task",
        "Reverse the last task list",
        "What was the last task",
        "Write down the last change",
    ],
}


# Sentences that are nearly one of our phrases (the keys): the same start with
# another ending, a similar sound, the phrase inside a longer request. Longer
# ones are also cut early and late, so some cuts are the phrase itself.
CLOSE = {
    "dev": {
        "undo": [
            "Undo the formatting in the title",
            "Undo Maria's edits",
            "On due",
            "And do the dishes",
            "Undo button",
        ],
        "undo that": [
            "Undo that last edit in the document",
            "Under that",
            "Undo that button for me",
            "Untie that",
            "And do that for Bob",
        ],
        "undo it": ["Undo it in the other window", "Undo its settings", "Until it stops", "And do it again"],
        "undo the last one": ["Undo the last one in the list", "And do the last one first", "Under the last one"],
        "undo everything": [
            "Undo everything in the second paragraph",
            "Undo everything I did on Monday",
            "And do everything else",
        ],
        "undo the last task": [
            "Undo the last paragraph",
            "Undo the last two edits in the table",
            "Undo the last ask",
            "Under the last task",
            "Undo my last message to Bob",
        ],
        "roll back the last task": [
            "Roll back the last update",
            "Roll back the last update of the app",
            "Rolled bag the last task",
            "Roll back the last ask",
            "Roll back the blind",
            "Roll back the last task in the project plan to Monday",
        ],
        "reverse the last task": [
            "Reverse the last sentence",
            "Rehearse the last task",
            "Reverse the last ask",
            "Reverse the last two photos",
            "Reverse the last task list and print it",
            "Rivers, the last task",
        ],
    },
    "test": {
        "undo": ["Undo the changes in the footer", "Undo Peter's comments", "Undue", "And do the laundry", "Undo menu"],
        "undo that": [
            "Undo that crop on the photo",
            "Onto that",
            "Undo that lock for me",
            "Unload that",
            "And do that for Anna",
        ],
        "undo it": ["Undo it on the other page", "Undo its colours", "Unto it", "And do it later"],
        "undo the last one": ["Undo the last one on the page", "And do the last one next", "Until the last one"],
        "undo everything": [
            "Undo everything in the third column",
            "Undo everything Peter wrote",
            "And do everything today",
        ],
        "undo the last task": [
            "Undo the last heading",
            "Undo the last three rows in the sheet",
            "Undo the last desk",
            "And do the last task",
            "Undo my last reply to Anna",
        ],
        "roll back the last task": [
            "Roll back the last version",
            "Roll back the last version of the file",
            "Rolled back the last tax",
            "Roll back the last test",
            "Roll back the carpet",
            "Roll back the last task on the board to Friday",
        ],
        "reverse the last task": [
            "Reverse the last word",
            "Rehearsed the last task",
            "Reverse the last mask",
            "Reverse the last four slides",
            "Reverse the last task name and save it",
            "Reserve the last desk",
        ],
    },
}


# Commands that run without a model ("want": the kind and what it must do), the
# same words after other verbs, and requests that start or sound like them.
# `dev`: voices used before. `test`: "unseen" had said nothing in any set here
# (no English voice was left, so they read English with another language's
# sounds), "known" are English voices with new sentences.
COMMAND_VOICES = {
    "dev": {"known": DEV + ["Thomas", "Anna", "Alice", "Luciana", "Xander", "Lekha", "Soumya", "Vani"]},
    "test": {
        "unseen": ["Lana", "Laura", "Montse", "Ona", "Tina", "Aru", "Majed", "Meijia", "Sinji", "Tünde"],
        "known": TEST + ["Samantha", "Daniel (English (UK))", "Karen", "Moira", "Rishi (English (India))", "Tessa"],
    },
}
COMMANDS = {
    "dev": {
        "verbs": [
            "Type",
            "Write",
            "Enter",
            "Dictate",
            "Insert",
            "Type in",
            "Type out",
            "Type this",
            "Type the words",
            "Please type",
            "Write down",
            "Write the words",
        ],
        "words": ["hello world", "good morning team", "see you tomorrow", "sounds good"],
        "do": {
            "Open calculator": "open calculator",
            "Open Safari": "open safari",
            "Open Notes": "open notes",
            "Open Mail": "open mail",
            "Scroll down": "scroll down",
            "Scroll up": "scroll up",
            "Page down": "scroll down",
            "Press return": "press return",
            "Press escape": "press esc",
            "Press tab": "press tab",
            "Next tab": "press tab",
            "Zoom in": "press zoom",
            "Volume up": "press volumeup",
        },
        "not": [
            "Write a letter to Anna",
            "Write down the total",
            "Write unit tests",
            "Write Bob a message",
            "Write it again",
            "Write better headlines",
            "Write me a poem",
            "Like this post",
            "Like the second photo",
            "Try again",
            "Tight schedule this week",
            "Todd is late today",
            "Time for lunch",
            "Find hello world in the code",
            "Reply good morning team",
            "Hide the toolbar",
            "Open a new account",
            "Open the last email",
            "Please return the book",
            "Place the return order",
            "Press the blue button",
            "Typing is slow today",
            "What type is this file",
            "Types of clouds",
            "Right now",
            "Enter the meeting",
            "Insert two rows",
            "Insert a table",
            "Dictate a message to Bob",
            "Take the high road",
            "Tidy up my desktop",
            "Turn off the lights",
            "Tell the team good morning",
            "Hello world",
        ],
    },
    "test": {
        "verbs": ["Type", "Dictate", "Write", "Enter", "Insert"],
        "words": [
            "nice to meet you",
            "happy birthday Maria",
            "running ten minutes late",
            "talk soon",
            "lunch is ready",
        ],
        "do": {
            "Open Music": "open music",
            "Open Photos": "open photos",
            "Open Calendar": "open calendar",
            "Open Downloads": "open downloads",
            "Scroll down a little": "scroll down",
            "Page up": "scroll up",
            "Press enter": "press return",
            "Press space": "press space",
            "Press delete": "press delete",
            "Previous tab": "press tab",
            "Zoom out": "press zoom",
            "Volume down": "press volumedown",
        },
        "not": [
            "Write an essay about whales",
            "Write down my shopping list",
            "Write release notes",
            "Write Anna a reply",
            "Write that again",
            "Write shorter sentences",
            "Write him back",
            "Like the last comment",
            "Like her picture",
            "Try the other door",
            "Tight deadline on Friday",
            "Todd called this morning",
            "Time to go home",
            "Find happy birthday in my notes",
            "Reply talk soon",
            "Hide the sidebar",
            "Open a bank account",
            "Open the first attachment",
            "Please enter the room",
            "Place an order",
            "Press the red button",
            "Typing takes too long",
            "Which type of bread is this",
            "Typical Monday",
            "Right away",
            "Enter the competition",
            "Insert a page break",
            "Dictate a note to Maria",
            "Ride the bus home",
            "Tie the two files together",
            "Tap the first result",
            "Tell Maria happy birthday",
            "Nice to meet you",
            "Lunch is ready",
        ],
    },
}

# Phrases the apps could show as examples. "dev" picked SHOWN, the ones in
# "What can I say?"; "test" checks only those.
EXAMPLES = {
    "Scroll down": "scroll down",
    "Open calculator": "open calculator",
    "Open settings": "open settings",
    "Zoom in": "press zoom",
    "Take a screenshot": "press screenshot",
    "Turn the volume down": "press volumedown",
    "Make it louder": "press volumeup",
    "Mute the sound": "press mute",
    "Pause the music": "press playpause",
    "Next song": "press nexttrack",
    "Press enter": "press return",
    "Type sounds good": "type sounds good",
    "Type thank you": "type thank you",
    "Roll back the last task": "undo",
    "Cancel": "cancel",
}
SHOWN = [
    "Scroll down",
    "Open calculator",
    "Take a screenshot",
    "Turn the volume down",
    "Type sounds good",
    "Roll back the last task",
]


def E(language, names):
    return [f"{n} ({language})" for n in names]


# language: (dev voices, test voices)
LANGUAGE_VOICES = {
    "es": (
        ["Mónica (Spanish (Spain))"] + E("Spanish (Mexico)", ["Eddy", "Flo", "Reed"]) + E("Spanish (Spain)", ["Rocko"]),
        ["Paulina (Spanish (Mexico))"] + E("Spanish (Spain)", ["Grandma", "Grandpa", "Sandy", "Shelley"]),
    ),
    "fr": (
        ["Thomas"] + E("French (France)", ["Eddy", "Flo"]) + E("French (Canada)", ["Reed", "Rocko"]),
        ["Amélie", "Jacques"] + E("French (France)", ["Grandma", "Sandy", "Shelley"]),
    ),
    "de": (
        ["Anna"] + E("German (Germany)", ["Eddy", "Flo", "Reed", "Rocko"]),
        E("German (Germany)", ["Grandma", "Grandpa", "Sandy", "Shelley"]),
    ),
    "it": (
        ["Alice"] + E("Italian (Italy)", ["Eddy", "Flo", "Reed", "Rocko"]),
        E("Italian (Italy)", ["Grandma", "Grandpa", "Sandy", "Shelley"]),
    ),
    "pt": (
        ["Luciana"] + E("Portuguese (Brazil)", ["Eddy", "Flo", "Reed", "Rocko"]),
        ["Joana"] + E("Portuguese (Brazil)", ["Grandma", "Grandpa", "Sandy", "Shelley"]),
    ),
    "nl": (["Xander"], ["Ellen"]),
}
LANGUAGE_UNDO = {
    "es": ["Deshacer", "Deshaz eso", "Deshazlo", "Deshaz lo último", "Deshaz todo"],
    "fr": ["Annule ça", "Défais ça", "Annule la dernière action", "Annule tout"],
    "de": ["Rückgängig", "Mach das rückgängig", "Mach alles rückgängig", "Mach das letzte rückgängig"],
    "it": ["Annulla l'ultima azione", "Annulla tutto", "Annulla questo"],
    "pt": ["Desfazer", "Desfaça isso", "Desfaz tudo", "Desfazer a última ação"],
    "nl": ["Ongedaan maken", "Maak dat ongedaan", "Maak alles ongedaan"],
}
LANGUAGE_STOP = {
    "es": ["Para", "Cancela", "Alto"],
    "fr": ["Arrête", "Annule", "Stop"],
    "de": ["Stopp", "Abbrechen", "Hör auf"],
    "it": ["Fermati", "Annulla", "Basta"],
    "pt": ["Pare", "Cancela", "Parar"],
    "nl": ["Stop", "Annuleren", "Hou op"],
}
# language: (dev requests, test requests)
LANGUAGE_REQUESTS = {
    "es": (
        [
            "Abre la carpeta de descargas",
            "Mueve el informe al escritorio",
            "Envía un mensaje a Carlos",
            "Pon un temporizador de diez minutos",
            "Hazlo",
            "Haz eso",
            "Cierra esta ventana",
            "Busca vuelos a Madrid",
        ],
        [
            "Baja el volumen de la música",
            "Borra el segundo párrafo",
            "Escribe un correo a María sobre el presupuesto",
            "Recuérdame llamar al médico mañana",
            "Hazlo ahora",
            "Crea una carpeta con el nombre Facturas",
        ],
    ),
    "fr": (
        [
            "Ouvre le dossier des téléchargements",
            "Déplace le rapport sur le bureau",
            "Envoie un message à Carlos",
            "Mets un minuteur de dix minutes",
            "Fais ça",
            "Ferme cette fenêtre",
            "Cherche des vols pour Madrid",
        ],
        [
            "Baisse le volume de la musique",
            "Supprime le deuxième paragraphe",
            "Écris un courriel à Marie au sujet du budget",
            "Rappelle-moi d'appeler le médecin demain",
            "Fais-le maintenant",
            "Crée un dossier avec le nom Factures",
        ],
    ),
    "de": (
        [
            "Öffne den Ordner mit den Downloads",
            "Verschiebe den Bericht auf den Schreibtisch",
            "Schick eine Nachricht an Karl",
            "Stell einen Timer auf zehn Minuten",
            "Mach das",
            "Schließ dieses Fenster",
            "Such nach Flügen nach Madrid",
        ],
        [
            "Mach die Musik leiser",
            "Lösche den zweiten Absatz",
            "Schreib eine E-Mail an Maria über das Budget",
            "Erinnere mich morgen an den Arzt",
            "Mach das jetzt",
            "Erstelle einen Ordner mit dem Namen Rechnungen",
        ],
    ),
    "it": (
        [
            "Apri la cartella dei download",
            "Sposta il rapporto sulla scrivania",
            "Manda un messaggio a Carlo",
            "Imposta un timer di dieci minuti",
            "Fallo",
            "Chiudi questa finestra",
            "Cerca voli per Madrid",
        ],
        [
            "Abbassa il volume della musica",
            "Cancella il secondo paragrafo",
            "Scrivi una mail a Maria sul budget",
            "Ricordami di chiamare il medico domani",
            "Fallo adesso",
            "Crea una cartella con il nome Fatture",
        ],
    ),
    "pt": (
        [
            "Abra a pasta de downloads",
            "Mova o relatório para a área de trabalho",
            "Envie uma mensagem para o Carlos",
            "Coloque um timer de dez minutos",
            "Faça isso",
            "Feche esta janela",
            "Procure voos para Madri",
        ],
        [
            "Abaixe o volume da música",
            "Apague o segundo parágrafo",
            "Escreva um email para a Maria sobre o orçamento",
            "Lembre-me de ligar para o médico amanhã",
            "Faça isso agora",
            "Crie uma pasta com o nome Faturas",
        ],
    ),
    "nl": (
        [
            "Open de map met downloads",
            "Verplaats het rapport naar het bureaublad",
            "Stuur een bericht naar Karel",
            "Zet een timer op tien minuten",
            "Doe dat",
            "Sluit dit venster",
            "Zoek vluchten naar Madrid",
        ],
        [
            "Zet de muziek zachter",
            "Verwijder de tweede alinea",
            "Schrijf een mail aan Maria over het budget",
            "Herinner me morgen aan de dokter",
            "Doe dat nu",
            "Maak een map met de naam Facturen",
        ],
    ),
}


def save(p, a):
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(np.clip(a, -32768, 32767).astype(np.int16).tobytes())


def say(p, voice, text, rate=None):
    """250 ms of quiet, the words, 120 ms of quiet; returns the samples and the length of the words."""
    raw = p.with_suffix(".raw.wav")
    speed = ["-r", str(rate)] if rate else []
    subprocess.run(["say", "-v", voice, "-o", str(raw), "--data-format=LEI16@24000", *speed, text], check=True)
    with wave.open(str(raw)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
    raw.unlink()
    loud = np.flatnonzero(np.abs(a) > 60)
    a = a[max(0, loud[0] - 240) : loud[-1] + 240]
    rng = np.random.default_rng(zlib.crc32(p.name.encode()))
    b = np.concatenate([np.zeros(6000), a, np.zeros(2880)])
    b += rng.normal(0, 18, len(b))
    save(p, b)
    return b, len(a), rng


def make(job):
    out, name, row, rate, cuts = job
    p = out / f"{name}.wav"
    b, n, rng = say(p, row["voice"], row["text"], rate)
    rows = [row | {"path": str(p)}]
    for low, high in cuts:  # the keys let go in the middle of the request
        part = rng.uniform(low, high)
        q = out / f"{name}_cut{int(part * 100)}.wav"
        save(q, b[: 6000 + int(n * part)])
        rows.append(row | {"path": str(q), "kind": "cut"})
    return rows


def jobs(kind, which, out):
    voices = DEV if which == "dev" else TEST
    if kind == "undo":
        rates = [None] if which == "dev" else [None, 220]
        for v, voice in enumerate(voices):
            for k, texts in (("undo", UNDO), ("stop", STOP), ("not", NOT_UNDO)):
                for i, text in enumerate(texts):
                    for rate in rates:
                        yield out, f"{v}_{k}_{i:02d}_{rate or 0}", {"voice": voice, "kind": k, "text": text}, rate, ()
    elif kind == "phrases":
        rates = [None] if which == "dev" else [None, 150, 220]
        for v, voice in enumerate(voices):
            for k, texts in (("undo", PHRASES["undo"]), ("not", PHRASES[which])):
                for i, text in enumerate(texts):
                    for rate in rates:
                        row = {"voice": voice, "kind": k, "text": text}
                        early = ((0.45, 0.7),) if k == "not" and len(text.split()) > 4 else ()
                        yield out, f"{v}_{k}_{i:02d}_{rate or 0}", row, rate, early
    elif kind == "task":
        for v, voice in enumerate(TASK_VOICES[which]):
            for k, texts in (("undo", TASK["undo"]), ("not", TASK[which])):
                for i, text in enumerate(texts):
                    for rate in (160, 200, 235):
                        early = ((0.45, 0.7), (0.7, 0.9)) if k == "not" and len(text.split()) > 4 else ()
                        yield out, f"{v}_{k}_{i:02d}_{rate}", {"voice": voice, "kind": k, "text": text}, rate, early
    elif kind == "close":
        for v, voice in enumerate(TASK_VOICES[which]):
            for i, (phrase, near) in enumerate(CLOSE[which].items()):
                for rate in (170, 215):
                    row = {"voice": voice, "phrase": phrase}
                    yield out, f"{v}_undo_{i}_{rate}", row | {"kind": "undo", "text": phrase.capitalize()}, rate, ()
                    for n, text in enumerate(near):
                        early = ((0.3, 0.6), (0.6, 0.92)) if len(text.split()) > 4 else ()
                        yield out, f"{v}_not_{i}{n}_{rate}", row | {"kind": "not", "text": text}, rate, early
    elif kind == "examples":
        for v, voice in enumerate(DEV if which == "dev" else sum(COMMAND_VOICES["test"].values(), [])):
            for i, (text, want) in enumerate(EXAMPLES.items()):
                if which == "test" and text not in SHOWN:
                    continue
                row = {"voice": voice, "group": "", "kind": "do", "text": text, "want": want}
                yield out, f"{v}_{i:02d}", row, None, ()
    elif kind == "commands":
        said = COMMANDS[which]
        texts = [(f"{verb} {words}", "type", f"type {words}") for verb in said["verbs"] for words in said["words"]]
        texts += [(text, "do", want) for text, want in said["do"].items()]
        texts += [(text, "not", "") for text in said["not"]]
        for group, names in COMMAND_VOICES[which].items():
            for v, voice in enumerate(names):
                for i, (text, k, want) in enumerate(texts):
                    row = {"voice": voice, "group": group, "kind": k, "text": text, "want": want}
                    yield out, f"{group}{v}_{k}_{i:02d}", row, None, ()
    elif kind == "cut":
        for v, voice in enumerate(voices):
            for i, text in enumerate(REQUESTS[which]):
                row = {"voice": voice, "kind": "req", "text": text}
                yield out, f"{v}_req_{i:02d}", row, None, ((0.35, 0.6), (0.6, 0.85))
    else:
        side = 0 if which == "dev" else 1
        for lang, pair in LANGUAGE_VOICES.items():
            asked = LANGUAGE_REQUESTS[lang][side]
            for v, voice in enumerate(pair[side]):
                for k, texts in (("undo", LANGUAGE_UNDO[lang]), ("stop", LANGUAGE_STOP[lang]), ("req", asked)):
                    for i, text in enumerate(texts):
                        row = {"voice": voice, "kind": k, "text": text, "lang": lang}
                        cuts = ((0.4, 0.85),) if k == "req" and len(text.split()) > 2 else ()
                        yield out, f"{lang}_{v}_{k}_{i:02d}", row, None, cuts


if __name__ == "__main__":
    kind, which, folder = sys.argv[1:4]
    out = pathlib.Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    with cf.ThreadPoolExecutor(4) as ex:
        rows = [r for made in ex.map(make, jobs(kind, which, out)) for r in made]
    json.dump(rows, open(out / "set.json", "w"), indent=0, ensure_ascii=False)
    print(len(rows))
