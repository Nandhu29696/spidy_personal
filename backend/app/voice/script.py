"""The guided recording script (voice architecture VR-3, API spec §2 `GET /me/voice/script`).

English first. Arabic, Hindi and Tamil scripts come in V6. Each line has a
category; training is offered once enough accepted speech covers most
categories (V2). Every name, number and date in the lines is invented.
"""

CATEGORIES = ("statement", "question", "numbers", "dates", "excited", "calm", "fast", "slow", "pauses", "names")

_EN = [
    ("statement", "Your passport renewal is on the plan for next week."),
    ("statement", "I have added milk, bread and eggs to the shared shopping list."),
    ("statement", "The school fees are due at the end of the month."),
    ("question", "Would you like me to remind you on Thursday morning?"),
    ("question", "Shall I add this to the family calendar?"),
    ("question", "Which bank should the reminder mention?"),
    ("numbers", "You spent four hundred and twelve dirhams on groceries this month."),
    ("numbers", "The reference number is seven, three, nine, one, zero, five."),
    ("dates", "The visa expires on the fourteenth of March, twenty thirty one."),
    ("dates", "Your appointment is on Sunday the second of February at half past nine."),
    ("excited", "Great news, everything for the trip is ready!"),
    ("excited", "Well done, the budget came in under target this month!"),
    ("calm", "There is nothing urgent today. Take your time."),
    ("calm", "Everything is in order. I will let you know if anything changes."),
    ("fast", "Milk, bread, eggs, rice, tea, and two bottles of water."),
    ("slow", "Please check the document carefully before you approve it."),
    ("pauses", "First the passport. Then the visa. After that, the Emirates ID."),
    ("pauses", "If it is late, and only then, I will send a second reminder."),
    ("names", "Lina, Adam and Omar are all on the shared list."),
    ("names", "Remind Sara Haddad about the dentist at Al Wasl clinic."),
]

SCRIPTS = {"en": [{"id": f"en-{cat[:3]}-{i:02d}", "category": cat, "text": text}
                  for i, (cat, text) in enumerate(_EN, start=1)]}
