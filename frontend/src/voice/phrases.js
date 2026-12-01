// What voice itself says (cues, "say it again", options), in the chat's language (MULTILINGUAL_PROMPT.md Stage 6).
// The chat's language comes from /api/language (the server decides it: app/services/multilingual.py); null = English.
// DRAFT translations, reviewed with the rest of the catalogue (MULTILINGUAL_AUDIT.md decision 2).

const PHRASES = {
  script: {
    en: "I could not read that clearly. Say it again, or type it.",
    hi: "मैं साफ़ नहीं समझ पाया। फिर से बोलिए, या लिख दीजिए।",
    "hi-latn": "Main saaf nahi samajh paya. Phir se boliye, ya likh dijiye.",
    mr: "मला नीट समजले नाही. पुन्हा सांगा, किंवा टाइप करा.",
    "mr-latn": "Mala neet samajle nahi. Punha sanga, kinva type kara.",
  },
  again: { en: "Okay. Say it again.", hi: "ठीक है। फिर से बोलिए।", "hi-latn": "Theek hai. Phir se boliye.",
           mr: "ठीक आहे. पुन्हा सांगा.", "mr-latn": "Theek aahe. Punha sanga." },
  onScreen: { en: "The answer is on screen.", hi: "जवाब स्क्रीन पर है।", "hi-latn": "Jawab screen par hai.",
              mr: "उत्तर स्क्रीनवर आहे.", "mr-latn": "Uttar screen var aahe." },
  multi: {
    en: "Tick the ones that apply on screen, then select Done.",
    hi: "स्क्रीन पर जो लागू हों उन्हें चुनें, फिर Done दबाएँ।",
    "hi-latn": "Screen par jo laagu hon unhe chuniye, phir Done dabaiye.",
    mr: "स्क्रीनवर जे लागू आहेत ते निवडा, मग Done दाबा.",
    "mr-latn": "Screen var je lagu aahet te nivada, mag Done daba.",
  },
  pickOne: {
    en: "Pick one of the options on screen, or say it.",
    hi: "स्क्रीन पर दिए विकल्पों में से एक चुनें, या बोलें।",
    "hi-latn": "Screen par diye options mein se ek chuniye, ya boliye.",
    mr: "स्क्रीनवरील पर्यायांपैकी एक निवडा, किंवा सांगा.",
    "mr-latn": "Screen varil options paiki ek nivada, kinva sanga.",
  },
  options: { en: "Options:", hi: "विकल्प:", "hi-latn": "Options:", mr: "पर्याय:", "mr-latn": "Options:" },
  or: { en: "or", hi: "या", "hi-latn": "ya", mr: "किंवा", "mr-latn": "kinva" },
  sayYes: {
    en: "Say yes if it is correct, or say the right answer.",
    hi: "सही हो तो हाँ बोलिए, या सही जवाब बोलिए।",
    "hi-latn": "Sahi ho to haan boliye, ya sahi jawab boliye.",
    mr: "बरोबर असेल तर हो म्हणा, किंवा योग्य उत्तर सांगा.",
    "mr-latn": "Barobar asel tar ho mhana, kinva yogya uttar sanga.",
  },
  preview: {                                          // VOICE_V2 stage 2: Voice settings › Preview
    en: "Hello. This is how 9paisa will sound. A loan of 25 lakh rupees at 8.5 percent.",
    hi: "नमस्ते। 9paisa की आवाज़ ऐसी सुनाई देगी। 25 लाख रुपये का लोन, 8.5 प्रतिशत पर।",
    "hi-latn": "Namaste. 9paisa ki awaaz aisi sunai degi. 25 lakh rupaye ka loan, 8.5 percent par.",
    mr: "नमस्कार. 9paisa चा आवाज असा ऐकू येईल. 25 लाख रुपयांचे कर्ज, 8.5 टक्क्यांनी.",
    "mr-latn": "Namaskar. 9paisa cha awaaj asa aiku yeil. 25 lakh rupayanche karj, 8.5 takkyanni.",
  },
  // VOICE_V2 stage 3: said the moment a question goes to the answer engine (session.js ackKey)
  ackPolicy: { en: "Checking the policies.", hi: "पॉलिसी देख रहा हूँ।", "hi-latn": "Policy dekh raha hoon.",
               mr: "पॉलिसी तपासत आहे.", "mr-latn": "Policy tapasat aahe." },
  ackBankers: { en: "Looking up the bankers.", hi: "बैंकर देख रहा हूँ।", "hi-latn": "Banker dekh raha hoon.",
                mr: "बँकर शोधत आहे.", "mr-latn": "Banker shodhat aahe." },
  ackBanks: { en: "Checking lenders for this case.", hi: "इस केस के लिए बैंक देख रहा हूँ।",
              "hi-latn": "Is case ke liye bank dekh raha hoon.", mr: "या केससाठी बँका तपासत आहे.",
              "mr-latn": "Ya case sathi banka tapasat aahe." },
  ackResult: { en: "Checking this result.", hi: "यह रिज़ल्ट देख रहा हूँ।", "hi-latn": "Yeh result dekh raha hoon.",
               mr: "हा निकाल तपासत आहे.", "mr-latn": "Ha nikal tapasat aahe." },
  ackCase: { en: "Reading the case details.", hi: "केस की जानकारी पढ़ रहा हूँ।", "hi-latn": "Case ki jaankari padh raha hoon.",
             mr: "केसची माहिती वाचत आहे.", "mr-latn": "Case chi mahiti vachat aahe." },
  ackDoc: { en: "Checking your documents.", hi: "आपके दस्तावेज़ देख रहा हूँ।", "hi-latn": "Aapke documents dekh raha hoon.",
            mr: "तुमची कागदपत्रे तपासत आहे.", "mr-latn": "Tumchi kagadpatre tapasat aahe." },
  oneMoment: { en: "One moment.", hi: "एक पल।", "hi-latn": "Ek pal.", mr: "एक क्षण.", "mr-latn": "Ek kshan." },
  checking: {
    en: "Still checking the figures.", hi: "आंकड़े अभी जाँचे जा रहे हैं।", "hi-latn": "Figures abhi check ho rahe hain.",
    mr: "आकडे अजून तपासले जात आहेत.", "mr-latn": "Figures ajun tapasle jat aahet.",
  },
};

export function phrase(key, lang) {
  const p = PHRASES[key];
  return (p && (p[lang] || p.en)) || "";
}

// Yes / no / stop / more in every form the partner may say them (a transcript in Devanagari or English letters).
const END = "(?=$|[\\s.,!?।])";
export const YES = new RegExp(
  "^(yes|yeah|yep|yup|correct|right|that'?s right|haan|haa|han|ha|ji|ji haan|haan ji|theek hai|thik hai|ok|okay|sahi|" +
  "sahi hai|bilkul|ho|hoy|hoye|barobar|barobar aahe|हो|होय|हाँ|हां|हा|जी|हाँ जी|हां जी|जी हाँ|बरोबर|बरोबर आहे|सही|" +
  "सही है|ठीक है|बिल्कुल)" + END + "[\\s.,!।]*(correct|hai|ji|आहे|है|जी)?[.!।]?$", "i");
export const NO = new RegExp(
  "^(no|nope|nahi|nahin|na|nako|galat|chuk|wrong|not correct|incorrect|नाही|नहीं|नही|ना|नको|गलत|चूक)" + END +
  "[\\s.,!।]*", "i");
export const STOP = new RegExp("^(stop|stop it|bas|chup|ruko?|enough|thamba|बस|रुको|थांबा|पुरे)[.!।]?$", "i");
export const MORE = new RegExp(
  "^(more|say more|tell me more|continue|go on|aur|aur batao|aage|aage batao|ajun|anakhi sang|पुढे|अजून|आणखी सांगा|" +
  "और बताओ|आगे बताओ)[.!।]?$", "i");
