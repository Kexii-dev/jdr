// Voix : synthèse vocale sur la TV, dictée sur le téléphone.
// Les deux passent par l'API Web Speech du navigateur : rien à installer,
// aucun service à payer. La qualité dépend des voix du système.

export const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;

/** Voix françaises disponibles, les plus naturelles d'abord. */
export function frenchVoices(): SpeechSynthesisVoice[] {
  if (!canSpeak) return [];
  const score = (v: SpeechSynthesisVoice) =>
    (/natural|neural|premium|enhanced|google/i.test(v.name) ? 2 : 0) + (v.lang === "fr-FR" ? 1 : 0);
  return speechSynthesis
    .getVoices()
    .filter((v) => v.lang.toLowerCase().startsWith("fr"))
    .sort((a, b) => score(b) - score(a));
}

/** Lit un texte, phrase par phrase (Chrome coupe les énoncés trop longs). */
export function say(text: string, voiceName?: string) {
  if (!canSpeak) return;
  const voice = frenchVoices().find((v) => v.name === voiceName) ?? frenchVoices()[0];
  const sentences = text.match(/[^.!?…]+[.!?…]*["»]?\s*/g) ?? [text];
  for (const s of sentences) {
    if (!s.trim()) continue;
    const u = new SpeechSynthesisUtterance(s.trim());
    u.lang = voice?.lang ?? "fr-FR";
    if (voice) u.voice = voice;
    u.rate = 1;
    speechSynthesis.speak(u);
  }
}

export function hush() {
  if (canSpeak) speechSynthesis.cancel();
}

// --- Dictée ------------------------------------------------------------

interface Recognition {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  start(): void;
  stop(): void;
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onend: (() => void) | null;
  onerror: ((e: { error: string }) => void) | null;
}
type RecognitionCtor = new () => Recognition;

const Rec: RecognitionCtor | undefined =
  typeof window === "undefined"
    ? undefined
    : ((window as unknown as Record<string, RecognitionCtor | undefined>).SpeechRecognition ??
      (window as unknown as Record<string, RecognitionCtor | undefined>).webkitSpeechRecognition);

/** Le navigateur sait-il dicter ? Il faut aussi une page sécurisée (https ou localhost). */
export const canListen = !!Rec;
export const listenNeedsHttps = !!Rec && typeof window !== "undefined" && !window.isSecureContext;

/**
 * Écoute une phrase. `onText` reçoit le texte reconnu au fil de l'eau ;
 * renvoie une fonction pour arrêter.
 */
export function listen(onText: (text: string) => void, onEnd: (error?: string) => void): () => void {
  if (!Rec) {
    onEnd("unsupported");
    return () => {};
  }
  const rec = new Rec();
  rec.lang = "fr-FR";
  rec.interimResults = true;
  rec.continuous = false;
  let failed: string | undefined;
  rec.onresult = (e) => {
    let text = "";
    for (let i = 0; i < e.results.length; i++) text += e.results[i][0].transcript;
    onText(text);
  };
  rec.onerror = (e) => (failed = e.error);
  rec.onend = () => onEnd(failed);
  rec.start();
  return () => rec.stop();
}
