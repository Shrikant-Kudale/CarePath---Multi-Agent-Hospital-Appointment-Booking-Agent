"""Static reference data: specialties, doctors, symptom dictionary and red-flag rules.

Everything here is plain Python so it loads instantly (no database round trip).
"""
from typing import Dict, List, Tuple

# ---------------------------------------------------------------- specialties
# key -> (label, one-line description)
SPECIALTIES: Dict[str, Tuple[str, str]] = {
    "general": ("General Medicine", "Fever, infections, diabetes and blood pressure follow-ups, general check-ups"),
    "cardiology": ("Cardiology", "Heart, blood pressure and circulation"),
    "neurology": ("Neurology", "Brain, nerves, headaches, seizures and movement disorders"),
    "dermatology": ("Dermatology", "Skin, hair and nails"),
    "orthopedics": ("Orthopedics", "Bones, joints, muscles and sports injuries"),
    "pediatrics": ("Pediatrics", "Health care for babies, children and teenagers"),
    "ent": ("ENT", "Ear, nose and throat"),
    "ophthalmology": ("Ophthalmology", "Eye care and vision"),
    "gynecology": ("Gynecology", "Women's health, pregnancy and periods"),
    "gastroenterology": ("Gastroenterology", "Stomach, liver and digestion"),
    "pulmonology": ("Pulmonology", "Lungs and breathing"),
    "psychiatry": ("Psychiatry", "Mental health, sleep and stress"),
    "urology": ("Urology", "Kidney, bladder and urinary health"),
    "endocrinology": ("Endocrinology", "Diabetes, thyroid and hormones"),
    "dentistry": ("Dentistry", "Teeth, gums and oral health"),
}

# words people use for a *doctor type* (not a symptom) -> specialty
SPECIALTY_WORDS = {
    "general": "general-physician gp family-doctor physician general-medicine",
    "cardiology": "cardiology cardiologist cardiac heart-doctor heart",
    "neurology": "neurology neurologist neuro brain-doctor",
    "dermatology": "dermatology dermatologist derma skin-doctor skin",
    "orthopedics": "orthopedics orthopedic orthopaedic orthopaedics orthopedist ortho bone-doctor bones",
    "pediatrics": "pediatrics pediatric paediatrics paediatric pediatrician paediatrician kids-doctor child-specialist",
    "ent": "ent otolaryngologist ear-nose-throat",
    "ophthalmology": "ophthalmology ophthalmologist eye-doctor eye-specialist oculist optometrist",
    "gynecology": "gynecology gynecologist gynaecology gynaecologist gynec obgyn ob-gyn obstetrician lady-doctor",
    "gastroenterology": "gastroenterology gastroenterologist gastro stomach-doctor",
    "pulmonology": "pulmonology pulmonologist chest-physician lung-doctor chest-specialist",
    "psychiatry": "psychiatry psychiatrist psychologist therapist counsellor counselor",
    "urology": "urology urologist",
    "endocrinology": "endocrinology endocrinologist diabetologist hormone-doctor",
    "dentistry": "dentistry dentist dental tooth-doctor",
}

# ---------------------------------------------------------------- symptom dictionary
# Each specialty lists symptom phrases (lower case). Longer phrases score higher.
SYMPTOMS: Dict[str, List[str]] = {
    "cardiology": [
        "chest pain", "chest tightness", "chest pressure", "chest discomfort", "palpitations", "racing heart",
        "irregular heartbeat", "heart racing", "skipped beat", "fast heartbeat", "shortness of breath on exertion",
        "breathless climbing stairs", "swollen ankles", "high blood pressure", "hypertension", "low blood pressure",
        "angina", "heart murmur", "high cholesterol", "pain in left arm", "fainting on exertion", "heart check",
        "ecg", "echo", "cardiac", "heart attack history", "bypass follow up",
    ],
    "neurology": [
        "headache", "migraine", "severe headache", "dizziness", "vertigo", "spinning sensation", "seizure", "fits",
        "epilepsy", "numbness", "tingling", "pins and needles", "tremor", "shaking hands", "memory loss", "forgetfulness",
        "confusion", "stroke", "weakness on one side", "slurred speech", "facial droop", "balance problems",
        "fainting", "blackout", "parkinson", "neuropathy", "sciatica", "nerve pain", "trigeminal", "restless legs",
        "difficulty walking", "double vision with headache",
    ],
    "dermatology": [
        "skin rash", "rash", "itching", "itchy skin", "eczema", "acne", "pimples", "hair loss", "hair fall", "dandruff",
        "psoriasis", "skin allergy", "hives", "ringworm", "fungal infection", "dark spots", "pigmentation", "warts", "moles",
        "mole changing", "skin infection", "boils", "scabies", "dry skin", "peeling skin", "nail fungus", "sunburn",
        "vitiligo", "white patches", "skin lesion", "bumps on skin", "excessive sweating", "stretch marks",
    ],
    "orthopedics": [
        "knee pain", "joint pain", "back pain", "lower back pain", "neck pain", "shoulder pain", "hip pain", "ankle pain",
        "wrist pain", "elbow pain", "fracture", "broken bone", "sprain", "twisted ankle", "swollen joint", "arthritis",
        "osteoarthritis", "stiff joints", "muscle pain", "slipped disc", "spine", "heel pain", "plantar fasciitis",
        "sports injury", "ligament tear", "acl", "torn meniscus", "frozen shoulder", "tennis elbow", "bone pain",
        "cant bend knee", "joint replacement", "osteoporosis", "carpal tunnel",
    ],
    "pediatrics": [
        "child fever", "baby fever", "fever in child", "baby", "infant", "newborn", "toddler", "my child", "my son",
        "my daughter", "my kid", "kids", "vaccination", "vaccine", "immunization", "growth check", "not eating well child",
        "child cough", "child cold", "diaper rash", "teething", "colic", "child vomiting", "child diarrhea",
        "developmental delay", "bedwetting", "school going child", "adolescent", "well baby", "baby not feeding",
    ],
    "ent": [
        "sore throat", "throat pain", "ear pain", "earache", "ear infection", "blocked ear", "hearing loss", "ringing in ears",
        "tinnitus", "sinus", "sinusitis", "blocked nose", "stuffy nose", "runny nose", "nose bleed", "nosebleed", "tonsils",
        "tonsillitis", "hoarse voice", "voice loss", "snoring", "difficulty swallowing", "loss of smell", "post nasal drip",
        "allergic rhinitis", "sneezing", "vertigo with ear", "ear wax", "swollen glands in neck", "sleep apnea",
    ],
    "ophthalmology": [
        "eye pain", "red eye", "itchy eyes", "watery eyes", "blurred vision", "blurry vision", "vision loss", "eye infection",
        "pink eye", "conjunctivitis", "dry eyes", "eye strain", "floaters", "flashes of light", "cataract", "glaucoma",
        "eye checkup", "eye test", "spectacles", "glasses", "lens", "double vision", "swollen eyelid", "stye", "night blindness",
        "eye injury", "squint", "lazy eye", "eye pressure", "diabetic eye",
    ],
    "gynecology": [
        "irregular periods", "missed period", "painful periods", "heavy periods", "period pain", "menstrual cramps", "pcos", "pcod",
        "pregnancy", "pregnant", "antenatal", "prenatal", "postnatal", "pregnancy test positive", "morning sickness", "menopause",
        "hot flashes", "vaginal discharge", "vaginal itching", "pelvic pain", "breast lump", "breast pain", "white discharge",
        "fertility", "trying to conceive", "contraception", "birth control", "pap smear", "uterine fibroids", "ovarian cyst",
        "spotting between periods", "bleeding after menopause", "abortion", "delivery",
    ],
    "gastroenterology": [
        "stomach pain", "abdominal pain", "stomach ache", "belly pain", "acidity", "acid reflux", "heartburn", "gas", "bloating",
        "indigestion", "constipation", "diarrhea", "loose motions", "vomiting", "nausea", "blood in stool", "black stools",
        "jaundice", "yellow eyes", "liver problem", "fatty liver", "hepatitis", "gallstones", "piles", "hemorrhoids",
        "ulcer", "gerd", "loss of appetite", "weight loss with stomach", "difficulty swallowing food", "irritable bowel", "ibs",
        "food poisoning", "endoscopy", "colonoscopy",
    ],
    "pulmonology": [
        "shortness of breath", "difficulty breathing", "breathlessness", "wheezing", "asthma", "persistent cough", "chronic cough",
        "cough with blood", "cough for weeks", "dry cough", "chest congestion", "tightness in chest breathing", "copd",
        "bronchitis", "pneumonia", "tuberculosis", "tb", "lung infection", "breathing problem", "oxygen low", "smoker cough",
        "pulmonary function test", "pft", "sleep apnea", "chest x-ray abnormal",
    ],
    "psychiatry": [
        "anxiety", "panic attack", "depression", "feeling low", "feeling sad", "sadness", "stress", "burnout", "insomnia",
        "cant sleep", "sleep problems", "mood swings", "irritability", "overthinking", "ocd", "obsessive thoughts", "phobia",
        "addiction", "alcohol dependence", "smoking cessation", "adhd", "trouble concentrating", "loss of interest",
        "anger issues", "trauma", "ptsd", "grief", "counselling", "therapy", "eating disorder", "hearing voices",
    ],
    "urology": [
        "burning urination", "painful urination", "frequent urination", "blood in urine", "urine infection", "uti",
        "kidney stone", "kidney stones", "flank pain", "difficulty urinating", "weak urine stream", "urinary retention",
        "prostate", "enlarged prostate", "bladder", "incontinence", "leaking urine", "testicular pain", "scrotal swelling",
        "erectile dysfunction", "low sperm count", "vasectomy", "foamy urine", "night time urination", "kidney pain",
    ],
    "endocrinology": [
        "diabetes", "high blood sugar", "blood sugar", "sugar level", "thyroid", "hypothyroidism", "hyperthyroidism", "goitre",
        "weight gain", "unexplained weight gain", "hormonal imbalance", "excessive thirst", "increased thirst", "pcos hormones",
        "growth problem", "short stature", "obesity", "insulin", "hba1c", "tired all the time thyroid", "cold intolerance",
        "heat intolerance", "vitamin d deficiency", "osteoporosis hormones", "cortisol",
    ],
    "dentistry": [
        "toothache", "tooth pain", "tooth ache", "cavity", "cavities", "bleeding gums", "swollen gums", "gum pain", "bad breath",
        "tooth sensitivity", "sensitive teeth", "broken tooth", "chipped tooth", "wisdom tooth", "root canal", "dental cleaning",
        "teeth cleaning", "braces", "aligners", "dentures", "jaw pain", "mouth ulcer", "mouth sores", "loose tooth", "dental checkup",
        "teeth whitening", "crown", "filling",
    ],
    "general": [
        "fever", "high fever", "cold", "cough", "flu", "body ache", "body pain", "weakness", "fatigue", "tired", "tiredness",
        "viral infection", "malaria", "dengue", "typhoid", "chikungunya", "headache with fever", "general checkup", "health checkup",
        "full body checkup", "routine checkup", "medical certificate", "blood test", "lab test", "not feeling well", "feeling unwell",
        "sore body", "chills", "loss of appetite", "sweating at night", "swelling", "dehydration", "follow up", "second opinion",
        "annual checkup", "vaccination for adults", "travel vaccination",
    ],
}

# Phrases that appear in several specialties get a small penalty for general; "general" is the fallback.
GENERAL_FALLBACK_WEIGHT = 0.6

# ---------------------------------------------------------------- red flags (safety triage)
# (regex, level, headline, advice)
RED_FLAGS: List[Tuple[str, str, str, str]] = [
    (r"\b(chest (pain|pressure|tightness)).*(breath|sweat|left arm|jaw|nausea|faint)|"
     r"\b(breath|sweat|left arm|jaw).*(chest (pain|pressure|tightness))",
     "emergency", "Possible cardiac emergency",
     "Chest pain with breathlessness, sweating or arm/jaw pain needs emergency care right now. "
     "Please go to the nearest emergency department or call your local emergency number (112 in India)."),
    (r"\b(slurred speech|face droop\w*|facial droop|sudden weakness|weakness on one side|sudden numbness|sudden confusion)\b",
     "emergency", "Possible stroke warning signs",
     "These can be signs of a stroke. Go to the emergency department immediately or call 112."),
    (r"\b(can'?t breathe|cannot breathe|struggling to breathe|severe (difficulty|trouble) breathing|choking|blue lips)\b",
     "emergency", "Severe breathing difficulty", "Go to the emergency department immediately or call 112."),
    (r"\b(unconscious|unresponsive|not waking up|passed out|collapsed)\b",
     "emergency", "Loss of consciousness", "Call 112 now. Do not wait for an appointment."),
    (r"\b(heavy bleeding|bleeding (a lot|heavily|won'?t stop)|severe bleeding|vomiting blood|coughing (up )?blood)\b",
     "emergency", "Serious bleeding", "Go to the emergency department immediately or call 112."),
    (r"\b(suicid\w*|kill myself|end my life|want to die|self[- ]harm)\b",
     "emergency", "You deserve support right now",
     "Please contact a crisis line or someone you trust immediately. In India you can call Tele-MANAS at 14416 or 112. "
     "If you are elsewhere, call your local emergency number."),
    (r"\b(overdose|poison\w*|swallowed (something|a|the)|anaphyla\w*|severe allergic)\b",
     "emergency", "Possible poisoning or severe allergic reaction", "Call 112 or go to the emergency department immediately."),
    (r"\b(seizure|having a fit|convulsion)\b",
     "urgent", "Seizure", "If this is happening now or lasted over 5 minutes, call 112. Otherwise we can book the earliest neurology slot."),
    (r"\b(chest pain|chest pressure)\b",
     "urgent", "Chest pain needs prompt review",
     "We will look for the earliest slot. If the pain is severe, spreading, or comes with breathlessness, go to the emergency department instead."),
    (r"\b(blood in (stool|urine)|black stools?|high fever|fever (for|since) (3|4|5|6|7|three|four|five|\d+) days?|severe (pain|headache))\b",
     "urgent", "Should be seen soon", "We will prioritise the earliest available slot."),
    (r"\b(pregnan\w*).*(bleeding|pain|cramp\w*)|\b(bleeding|pain|cramp\w*).*(pregnan\w*)\b",
     "urgent", "Pregnancy-related symptoms", "Please book the earliest slot, and visit emergency care if bleeding is heavy or pain is severe."),
]

# Wording that asks for a diagnosis or a prescription; CarePath books doctors, it does not give medical advice.
MEDICAL_ADVICE_PATTERN = (
    r"\b(do i have|diagnos\w*|what medicine|which medicine|what tablet|which tablet|what drug|prescri\w*|dosage|dose of|"
    r"am i having|is it a heart attack|is it cancer|treatment for|cure for|how to treat|what should i take)\b"
)

# ---------------------------------------------------------------- doctors
# id, name, specialty, qualification, years, languages, fee (INR), rating, room, shift key, days off (Mon=0), slot minutes, gender
SHIFTS = {
    "morning": [("09:00", "13:00")],
    "full": [("09:00", "13:00"), ("14:00", "17:30")],
    "afternoon": [("13:00", "18:00")],
    "evening": [("16:00", "20:00")],
    "split": [("10:00", "13:00"), ("16:00", "19:00")],
}

_D = [
    (1, "Dr. Anil Mehta", "cardiology", "MD, DM (Cardiology)", 18, "English, Hindi, Marathi", 900, 4.9, "C-101", "full", [6], 30, "M"),
    (2, "Dr. Kavita Rao", "cardiology", "MD, DM (Cardiology)", 12, "English, Hindi, Kannada", 800, 4.8, "C-102", "morning", [6], 30, "F"),
    (3, "Dr. Suresh Iyer", "cardiology", "MD, DNB (Cardiology)", 22, "English, Tamil, Hindi", 1000, 4.7, "C-103", "afternoon", [6, 2], 30, "M"),
    (4, "Dr. Imran Khan", "cardiology", "MD, DM (Cardiology)", 9, "English, Hindi, Urdu", 700, 4.6, "C-104", "split", [6], 30, "M"),
    (5, "Dr. Neha Sharma", "neurology", "MD, DM (Neurology)", 14, "English, Hindi", 900, 4.8, "N-201", "full", [6], 30, "F"),
    (6, "Dr. Rohit Banerjee", "neurology", "MD, DM (Neurology)", 11, "English, Hindi, Bengali", 800, 4.6, "N-202", "afternoon", [6, 5], 30, "M"),
    (7, "Dr. Meera Patil", "dermatology", "MD (Dermatology)", 10, "English, Hindi, Marathi", 600, 4.8, "D-301", "full", [6], 20, "F"),
    (8, "Dr. Arjun Nair", "dermatology", "MD, DVD", 7, "English, Malayalam, Hindi", 550, 4.5, "D-302", "evening", [6], 20, "M"),
    (9, "Dr. Vikram Joshi", "orthopedics", "MS (Ortho), DNB", 20, "English, Hindi, Marathi", 800, 4.7, "O-401", "full", [6], 30, "M"),
    (10, "Dr. Farah Siddiqui", "orthopedics", "MS (Ortho)", 8, "English, Hindi, Urdu", 700, 4.6, "O-402", "morning", [6], 30, "F"),
    (11, "Dr. Sanjay Desai", "general", "MD (General Medicine)", 16, "English, Hindi, Gujarati", 400, 4.7, "G-001", "full", [], 20, "M"),
    (12, "Dr. Pooja Reddy", "general", "MBBS, MD", 9, "English, Telugu, Hindi", 400, 4.8, "G-002", "morning", [6], 20, "F"),
    (13, "Dr. Thomas George", "general", "MBBS, DNB", 13, "English, Malayalam, Hindi", 400, 4.5, "G-003", "evening", [6], 20, "M"),
    (14, "Dr. Anjali Kulkarni", "pediatrics", "MD (Pediatrics)", 15, "English, Hindi, Marathi", 600, 4.9, "P-501", "full", [6], 20, "F"),
    (15, "Dr. Rahul Menon", "pediatrics", "MD, DCH", 8, "English, Malayalam, Hindi", 550, 4.6, "P-502", "afternoon", [6], 20, "M"),
    (16, "Dr. Deepak Verma", "ent", "MS (ENT)", 17, "English, Hindi", 600, 4.7, "E-601", "full", [6], 20, "M"),
    (17, "Dr. Shalini Bose", "ent", "MS (ENT), DNB", 10, "English, Bengali, Hindi", 600, 4.8, "E-602", "morning", [6], 20, "F"),
    (18, "Dr. Prakash Hegde", "ophthalmology", "MS (Ophthalmology)", 19, "English, Kannada, Hindi", 600, 4.7, "OP-701", "full", [6], 20, "M"),
    (19, "Dr. Nisha Kapoor", "ophthalmology", "MS, FRCS", 12, "English, Hindi, Punjabi", 650, 4.9, "OP-702", "afternoon", [6], 20, "F"),
    (20, "Dr. Lakshmi Krishnan", "gynecology", "MD, DGO", 21, "English, Tamil, Hindi", 800, 4.9, "GY-801", "full", [6], 30, "F"),
    (21, "Dr. Sunita Agarwal", "gynecology", "MS (OBG)", 14, "English, Hindi", 750, 4.7, "GY-802", "morning", [6], 30, "F"),
    (22, "Dr. Harish Gupta", "gastroenterology", "MD, DM (Gastro)", 15, "English, Hindi", 850, 4.7, "GA-901", "full", [6], 30, "M"),
    (23, "Dr. Ayesha Mirza", "gastroenterology", "MD, DM (Gastro)", 9, "English, Hindi, Urdu", 800, 4.6, "GA-902", "evening", [6], 30, "F"),
    (24, "Dr. Karan Malhotra", "pulmonology", "MD (Pulmonary Medicine)", 13, "English, Hindi, Punjabi", 800, 4.7, "PU-110", "full", [6], 30, "M"),
    (25, "Dr. Ritu Saxena", "psychiatry", "MD (Psychiatry)", 11, "English, Hindi", 900, 4.9, "PS-120", "split", [6], 30, "F"),
    (26, "Dr. Daniel Fernandes", "psychiatry", "MD, DPM", 16, "English, Konkani, Hindi", 900, 4.6, "PS-121", "afternoon", [6], 30, "M"),
    (27, "Dr. Manoj Pillai", "urology", "MS, MCh (Urology)", 18, "English, Malayalam, Hindi", 850, 4.7, "U-130", "full", [6], 30, "M"),
    (28, "Dr. Swati Kamath", "endocrinology", "MD, DM (Endocrinology)", 12, "English, Kannada, Hindi", 850, 4.8, "EN-140", "morning", [6], 30, "F"),
    (29, "Dr. Zoya Ali", "dentistry", "BDS, MDS", 8, "English, Hindi, Urdu", 500, 4.8, "DE-150", "full", [6], 30, "F"),
    (30, "Dr. Gautam Shetty", "dentistry", "BDS, MDS (Endodontics)", 14, "English, Tulu, Hindi", 550, 4.6, "DE-151", "evening", [6], 30, "M"),
]
DOCTORS: List[dict] = [
    {"id": i, "name": n, "specialty": s, "qualification": q, "experience": y, "languages": l, "fee": f, "rating": r,
     "room": room, "shift": sh, "days_off": off, "slot_minutes": sm, "gender": g}
    for (i, n, s, q, y, l, f, r, room, sh, off, sm, g) in _D
]

# Seeded patients. 1 and 2 are the demo sign-in profiles.
DEMO_PATIENTS = {
    1: {"name": "Anita Sharma", "phone": "9876543210", "age": 34, "gender": "Female"},
    2: {"name": "Ravi Kumar", "phone": "9123456780", "age": 52, "gender": "Male"},
}
SEED_NAMES = [
    "Priya Nair", "Amit Deshmukh", "Sneha Kulkarni", "Rahul Verma", "Divya Menon", "Karthik Rajan", "Fatima Sheikh", "Vivek Singh",
    "Ananya Iyer", "Rohan Gupta", "Meena Pillai", "Sandeep Patil", "Pooja Mishra", "Aditya Rao", "Nandini Das", "Imran Qureshi",
    "Shweta Joshi", "Manish Agarwal", "Lavanya Reddy", "Harsh Vora", "Kiran Bedi", "Tanvi Shah", "Suresh Kamat", "Aarti Bhatt",
    "Gaurav Malhotra", "Deepa Krishnan", "Yusuf Khan", "Isha Kapoor", "Naveen Hegde", "Rekha Menon", "Arvind Swamy", "Zara Ahmed",
    "Pratik Jain", "Mitali Sen", "Omkar Gokhale", "Bhavna Trivedi", "Ritesh Pandey", "Sunita Rathod", "Jaideep Roy", "Kavya Shetty",
]
VISIT_REASONS = {
    "general": ["Fever for 2 days", "Routine check-up", "Body ache and fatigue", "BP follow-up"],
    "cardiology": ["Chest discomfort", "ECG review", "BP follow-up", "Palpitations"],
    "neurology": ["Recurring migraine", "Dizziness", "Tingling in hands"],
    "dermatology": ["Skin rash", "Acne treatment", "Hair fall"],
    "orthopedics": ["Knee pain", "Back pain", "Post-fracture review"],
    "pediatrics": ["Vaccination", "Child fever", "Growth check"],
    "ent": ["Sore throat", "Ear pain", "Sinus congestion"],
    "ophthalmology": ["Eye check-up", "Blurred vision", "Dry eyes"],
    "gynecology": ["Antenatal visit", "Irregular periods", "Routine check-up"],
    "gastroenterology": ["Acidity", "Stomach pain", "Bloating"],
    "pulmonology": ["Persistent cough", "Asthma review", "Breathlessness"],
    "psychiatry": ["Sleep problems", "Anxiety", "Follow-up"],
    "urology": ["Burning urination", "Kidney stone follow-up", "Prostate check"],
    "endocrinology": ["Thyroid review", "Diabetes follow-up", "HbA1c review"],
    "dentistry": ["Toothache", "Dental cleaning", "Root canal follow-up"],
}
