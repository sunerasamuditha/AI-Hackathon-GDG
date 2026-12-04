/**
 * Authentic trilingual UI strings for Ellanga (English, rural Sinhala Kathika, Sri Lankan Tamil).
 * Zero Indian-Tamil drift terms: strictly குளம், குளக்கட்டு, வான், மதகு, சிறுபோகம்/பெரும்போகம்,
 * கமக்காரர் அமைப்பு, கிராம உத்தியோகத்தர்.
 */

import type { AlertLang, RegimeMode, RiskLevel, TankId, TankStaticSpec } from "./types";

export interface EllangaStrings {
  brandTitle: string;
  brandSubtitle: string;
  liveSse: string;
  offlineCache: string;
  reconnecting: string;
  sandboxLabel: string;
  clockLabel: string;
  langLabel: string;
  blackoutBtn: string;
  blackoutActiveBtn: string;
  blackoutBannerTitle: string;
  blackoutBannerDetail: string;
  themeToDark: string;
  themeToLight: string;
  outboxQueued: string;
  scenarios: {
    cyclone_ditwah_72h: string;
    aluth_divulwewa_seepage: string;
    yala_2026_drought: string;
  };
  regimes: Record<RegimeMode, string>;
  riskLevels: Record<RiskLevel, string>;
  tabs: {
    command: string;
    farmer: string;
    resilience: string;
    evals: string;
  };
  glossary: {
    tank: string;
    bund: string;
    sluice: string;
    spillway: string;
    goviSamithiya: string;
    gramaNiladhari: string;
    seepage: string;
    yala: string;
    maha: string;
  };
  farmer: {
    title: string;
    subtitle: string;
    liveVoiceTitle: string;
    liveVoiceSubtitle: string;
    mintTokenBtn: string;
    dictateBtn: string;
    stopDictateBtn: string;
    composerTitle: string;
    composerSubtitle: string;
    tankLabel: string;
    transcriptLabel: string;
    photoLabel: string;
    submitOnlineBtn: string;
    submitOfflineBtn: string;
    presetsLabel: string;
    presetAluth: string;
    presetClearSeep: string;
    presetBenign: string;
    rubricTitle: string;
    alertTitle: string;
    generateAlertBtn: string;
    generateTtsBtn: string;
    playAudioBtn: string;
    leakTesterTitle: string;
    leakTesterSubtitle: string;
    runAuditBtn: string;
    outboxTitle: string;
    prebuiltTitle: string;
  };
  resilience: {
    title: string;
    subtitle: string;
    faultsTitle: string;
    faultsSubtitle: string;
    edgeTitle: string;
    edgeSubtitle: string;
    sendPulseBtn: string;
    a2aTitle: string;
    mcpTitle: string;
    auditTitle: string;
    refreshBtn: string;
  };
  evals: {
    title: string;
    subtitle: string;
    sluiceChartTitle: string;
    sluiceChartSubtitle: string;
    yalaTitle: string;
    faultScoreTitle: string;
    tamilDriftTitle: string;
    giahsTitle: string;
    giahsSubtitle: string;
  };
}

export const TANK_NAMES_FALLBACK: Record<TankId, { en: string; si: string; ta: string }> = {
  badugama: { en: "Badugama Wewa", si: "බදුගම වැව", ta: "பதுகம குளம்" },
  vendarankulama: { en: "Vendarankulama Wewa", si: "වෙන්දරන්කුලම වැව", ta: "வெந்தரன்குளம்" },
  bulankulama: { en: "Bulankulama Wewa", si: "බුලන්කුලම වැව", ta: "புலன்குளம்" },
  meegassegama: { en: "Meegassegama Wewa", si: "මීගස්සේගම වැව", ta: "மீகஸ்ஸேகம குளம்" },
  alisthana: { en: "Alisthana Wewa", si: "අලිස්තාන වැව", ta: "அலிஸ்தான குளம்" },
  thirappane: { en: "Thirappane Wewa", si: "තිරප්පනේ වැව", ta: "திரப்பனை குளம்" },
};

export function getTankLocalizedName(
  specOrId: TankStaticSpec | TankId,
  lang: AlertLang
): string {
  if (typeof specOrId === "string") {
    return TANK_NAMES_FALLBACK[specOrId]?.[lang] ?? specOrId;
  }
  if (lang === "si") return specOrId.name_si;
  if (lang === "ta") return specOrId.name_ta;
  return specOrId.name_en;
}

const STRINGS: Record<AlertLang, EllangaStrings> = {
  en: {
    brandTitle: "Ellanga",
    brandSubtitle: "Thirappane 6-Tank Cascade · IWMI RR-48 Neuro-Symbolic Digital Twin",
    liveSse: "Live SSE",
    offlineCache: "Offline Dexie Cache",
    reconnecting: "Reconnecting",
    sandboxLabel: "Scenarios",
    clockLabel: "Virtual Clock",
    langLabel: "Language",
    blackoutBtn: "Simulate Network Blackout",
    blackoutActiveBtn: "Network Blackout Active",
    blackoutBannerTitle: "OFFLINE VILLAGE GATEWAY ACTIVE — Cellular/Cloud Backhaul Cut",
    blackoutBannerDetail:
      "Dexie IndexedDB is serving the latest cascade snapshot & 18 prebuilt audited alerts. Farmer seepage reports queue idempotently and run deterministic local IWMI safety overrides.",
    themeToDark: "Dark theme",
    themeToLight: "Light theme",
    outboxQueued: "queued offline",
    scenarios: {
      cyclone_ditwah_72h: "Cyclone Ditwah 72h",
      aluth_divulwewa_seepage: "Aluth Divulwewa Seepage",
      yala_2026_drought: "Yala 2026 Drought",
    },
    regimes: {
      maha_cyclone: "Maha Cyclone",
      maha_moderate: "Maha High-Head",
      yala_drought: "Yala Drought",
    },
    riskLevels: {
      nominal: "Nominal",
      watch: "Watch",
      warning: "Warning",
      critical: "Critical",
    },
    tabs: {
      command: "Face 1 · Cascade Command Twin",
      farmer: "Face 2 · Govi / Vivasayi Field PWA",
      resilience: "Face 3 · Edge, A2A/MCP & Guards",
      evals: "Face 4 · Public Evals & FAO-GIAHS",
    },
    glossary: {
      tank: "Wewa (Tank)",
      bund: "Wewkandiya (Bund)",
      sluice: "Sorowwa (Sluice)",
      spillway: "Wana (Spillway)",
      goviSamithiya: "Govi Samithiya",
      gramaNiladhari: "Grama Niladhari",
      seepage: "Bund Seepage",
      yala: "Yala (Bethma)",
      maha: "Maha",
    },
    farmer: {
      title: "Govi / Vivasayi Voice & Bund Seepage PWA",
      subtitle:
        "Field reporting for Vel Vidanes, Govi Samithiya leaders & Grama Niladharis with calibrated gemini-decision-1 triage and <=20s audited broadcasts.",
      liveVoiceTitle: "Gemini 3.8 Live Ephemeral Voice & Camera Session",
      liveVoiceSubtitle:
        "Master API keys never leave the backend. Browser requests a single-use v1beta token locked to Sri Lankan irrigation lexicon and non-blocking report_bund_seepage.",
      mintTokenBtn: "Mint Live Token",
      dictateBtn: "Push-to-Talk Dictate",
      stopDictateBtn: "Stop Listening",
      composerTitle: "Aluth Divulwewa Seepage & Bund Inspection Report",
      composerSubtitle:
        "Describe muddy seepage, sand boils, or sorowwa undermining and attach a bund photograph. Mutates fragility rho and re-runs OR-Tools crew dispatch.",
      tankLabel: "Target Tank (Wewa / Kulam)",
      transcriptLabel: "Field Observation Transcript (Sinhala / SL-Tamil / English)",
      photoLabel: "Bund Toe / Sorowwa Photograph (optional)",
      submitOnlineBtn: "Run Calibrated Seepage Triage",
      submitOfflineBtn: "Queue in Dexie Outbox & Run Local Safety Check",
      presetsLabel: "Field Report Presets",
      presetAluth: "Aluth Divulwewa Muddy Piping",
      presetClearSeep: "Clear Toe Sweating",
      presetBenign: "Routine Dry Walk-Over",
      rubricTitle: "Calibrated gemini-decision-1 Structural Rubric (0 Output Tokens)",
      alertTitle: "Audited <=20s Village Broadcast Alerts",
      generateAlertBtn: "Generate Audited Alert",
      generateTtsBtn: "Generate + Flash TTS",
      playAudioBtn: "Play WAV Broadcast",
      leakTesterTitle: "Sri Lankan Tamil Lexical Safety & Indian-Tamil Leak Gate",
      leakTesterSubtitle:
        "Test any draft Tamil or Sinhala alert against the deterministic lexical linter, 4-slot order [LOCATION]->[RISK]->[ACTION]->[DEADLINE], and <=20s cognitive cap.",
      runAuditBtn: "Audit & Sanitize Draft",
      outboxTitle: "Dexie 4 Offline Sync Outbox",
      prebuiltTitle: "18 Prebuilt Audited Offline Alerts (Dexie IndexedDB)",
    },
    resilience: {
      title: "Edge Telemetry, A2A v1.0 / Wired MCP & Runtime Fault Guards",
      subtitle:
        "Inspect live cryptographic ESP32-S3 telemetry, all 7 A2A AgentCards, 6 wired FastMCP tools, and inject FM-01..FM-04 failure modes live.",
      faultsTitle: "Live Fault-Injection Guards (FM-01 .. FM-04)",
      faultsSubtitle:
        "Every guard runs deterministically with OpenTelemetry trace IDs and SQLite WAL persistence.",
      edgeTitle: "Signed Virtual ESP32-S3 Telemetry Pulse & 2-State Kalman Filter",
      edgeSubtitle:
        "Wire-identical HTTPS/JSON + HMAC-SHA256 canonical signing and kinematic [h, dh/dt] residual gating.",
      sendPulseBtn: "Send Signed Virtual ESP32 Pulse",
      a2aTitle: "A2A v1.0 AgentCards (6 Govi Samithiya + Arbitrator)",
      mcpTitle: "Wired FastMCP Tool Catalog (ellanga-hydrology-mcp)",
      auditTitle: "SQLite WAL Audit Log & OpenTelemetry Traces",
      refreshBtn: "Refresh Live State",
    },
    evals: {
      title: "Public Verification Benchmarks & FAO-GIAHS Living Heritage Atlas",
      subtitle:
        "Real hydrology proofs, Yala equity metrics, 32/32 fault guard scoreboard, linguistic drift audit, and Sri Lanka's 5-zone Ellangawa ecological system.",
      sluiceChartTitle: "Cyclone Ditwah 45x Small-Sluice Physics Proof (Ponrajah 1984)",
      sluiceChartSubtitle:
        "Exact 24h maximum sorowwa drain capacity as a % of 300 mm Cyclone Ditwah storm runoff across all 6 Thirappane tanks.",
      yalaTitle: "Yala 2026 Drought Water Saved & Bethma Equity",
      faultScoreTitle: "Fault Guard Resilience Scoreboard (FM-01 .. FM-04)",
      tamilDriftTitle: "Vanilla LLM vs. Ellanga Sri Lankan Tamil Drift Audit",
      giahsTitle: "FAO-GIAHS Living Heritage Atlas · 5 Ellangawa Ecological Zones",
      giahsSubtitle:
        "Click any ancient dry-zone cascade zone to inspect its ecological function and exact coupling in Ellanga's physics & CP-SAT constraints.",
    },
  },
  si: {
    brandTitle: "එල්ලංගා (Ellanga)",
    brandSubtitle: "තිරප්පනේ වැව් 6 එල්ලංගා පද්ධතිය · IWMI RR-48 ඩිජිටල් නිවුන් නිරීක්ෂණාගාරය",
    liveSse: "සජීවී SSE",
    offlineCache: "නොබැඳි Dexie ගබඩාව",
    reconnecting: "යළි සම්බන්ධ වෙමින්",
    sandboxLabel: "අවස්ථා",
    clockLabel: "අතථ්‍ය ඔරලෝසුව",
    langLabel: "භාෂාව",
    blackoutBtn: "ජාල බිඳවැටීම අනුකරණය කරන්න",
    blackoutActiveBtn: "ජාල බිඳවැටීම සක්‍රීයයි",
    blackoutBannerTitle: "නොබැඳි ග්‍රාමීය ද්වාරය සක්‍රීයයි — ජංගම/වලාකුළු සබඳතාව විසන්ධි වී ඇත",
    blackoutBannerDetail:
      "Dexie IndexedDB මඟින් අවසන් එල්ලංගා තත්ත්වය සහ විගණනය කළ නොබැඳි අනතුරු ඇඟවීම් 18 සපයයි. ගොවි දිය කාන්දු වාර්තා පෝලිම්ගත වී දේශීය ආරක්ෂක නළාව පරීක්ෂා කෙරේ.",
    themeToDark: "අඳුරු තේමාව",
    themeToLight: "ආලෝක තේමාව",
    outboxQueued: "නොබැඳි පෝලිමේ",
    scenarios: {
      cyclone_ditwah_72h: "දිට්වා සුළි කුණාටුව (පැය 72)",
      aluth_divulwewa_seepage: "අලුත් දිවුල්වැව දිය කාන්දුව",
      yala_2026_drought: "2026 යල නියඟය",
    },
    regimes: {
      maha_cyclone: "මහ සුළි කුණාටු",
      maha_moderate: "මහ ඉහළ ජල මට්ටම",
      yala_drought: "යල නියඟය",
    },
    riskLevels: {
      nominal: "සාමාන්‍ය",
      watch: "විමසිලිමත්",
      warning: "අනතුරු ඇඟවීම",
      critical: "අතිශය අවදානම්",
    },
    tabs: {
      command: "මුහුණුවර 1 · එල්ලංගා පාලන නිවුන්න",
      farmer: "මුහුණුවර 2 · ගොවි හඬ හා දිය කාන්දු PWA",
      resilience: "මුහුණුවර 3 · එජ්, A2A/MCP හා ආරක්ෂක",
      evals: "මුහුණුවර 4 · විගණන හා FAO-GIAHS උරුමය",
    },
    glossary: {
      tank: "වැව",
      bund: "වැව් කණ්ඩිය",
      sluice: "සොරොව්ව",
      spillway: "වාන",
      goviSamithiya: "ගොවි සමිතිය",
      gramaNiladhari: "ග්‍රාම නිලධාරී",
      seepage: "දිය කාන්දුව",
      yala: "යල (බෙත්ම)",
      maha: "මහ",
    },
    farmer: {
      title: "ගොවි හඬ සහ වැව් කණ්ඩි දිය කාන්දු නිරීක්ෂණ PWA",
      subtitle:
        "වෙල් විදානේවරුන්, ගොවි සමිති නායකයින් සහ ග්‍රාම නිලධාරීන් සඳහා gemini-decision-1 වර්ගීකරණය සහ තත්පර 20ට අඩු විගණනය කළ නිවේදන.",
      liveVoiceTitle: "Gemini 3.8 Live තාවකාලික හඬ හා කැමරා සැසිය",
      liveVoiceSubtitle:
        "ප්‍රධාන API යතුරු කිසිවිටෙක බ්‍රවුසරයට නොයයි. සිංහල කථික වාරි වචන මාලාවට සීමා කළ එක්-වර ටෝකනයක් නිකුත් කෙරේ.",
      mintTokenBtn: "සජීවී ටෝකනය ලබාගන්න",
      dictateBtn: "කථා කර වාර්තා කරන්න",
      stopDictateBtn: "ශ්‍රවණය නවතන්න",
      composerTitle: "වැව් කණ්ඩියේ දිය කාන්දු වාර්තාව (අලුත් දිවුල්වැව ආකෘතිය)",
      composerSubtitle:
        "මඩ මිශ්‍ර දිය කාන්දුව, බුබුළු දැමීම හෝ සොරොව්ව අසල කාන්දුව සඳහන් කර ඡායාරූපයක් එක් කරන්න.",
      tankLabel: "ඉලක්කගත වැව",
      transcriptLabel: "ක්ෂේත්‍ර නිරීක්ෂණ සටහන (සිංහල / දෙමළ / ඉංග්‍රීසි)",
      photoLabel: "වැව් කණ්ඩියේ / සොරොව්වේ ඡායාරූපය (විකල්ප)",
      submitOnlineBtn: "දිය කාන්දු අවදානම් ඇගයීම ක්‍රියාත්මක කරන්න",
      submitOfflineBtn: "Dexie නොබැඳි පෝලිමට එක් කර දේශීය පරීක්ෂාව කරන්න",
      presetsLabel: "ක්ෂණික ක්ෂේත්‍ර වාර්තා",
      presetAluth: "අලුත් දිවුල්වැව මඩ කාන්දුව",
      presetClearSeep: "පැහැදිලි දිය කාන්දුව",
      presetBenign: "සාමාන්‍ය වියළි පරීක්ෂාව",
      rubricTitle: "ක්‍රමාංකිත gemini-decision-1 ව්‍යුහාත්මක අවදානම් ප්‍රතිඵලය",
      alertTitle: "විගණනය කළ තත්පර 20ට අඩු ග්‍රාමීය නිවේදන",
      generateAlertBtn: "විගණනය කළ නිවේදනය සාදන්න",
      generateTtsBtn: "නිවේදනය + හඬ (TTS)",
      playAudioBtn: "WAV නිවේදනය අසන්න",
      leakTesterTitle: "ශ්‍රී ලංකා දෙමළ / සිංහල කථික භාෂා ආරක්ෂක පරීක්ෂාව",
      leakTesterSubtitle:
        "ඉන්දියානු දෙමළ වචන කාන්දු වීම, සිංහල ZWJ නිරවද්‍යතාව සහ තත්පර 20 සීමාව පරීක්ෂා කරන්න.",
      runAuditBtn: "පෙළ විගණනය කර පිරිසිදු කරන්න",
      outboxTitle: "Dexie 4 නොබැඳි සමමුහුර්ත පෝලිම",
      prebuiltTitle: "පෙර-විගණනය කළ නොබැඳි නිවේදන 18 (Dexie IndexedDB)",
    },
    resilience: {
      title: "එජ් සංවේදක, A2A v1.0 / MCP සහ සජීවී දෝෂ-ආරක්ෂක",
      subtitle:
        "HMAC-SHA256 ESP32-S3 සංවේදක, A2A නියෝජිත කාඩ්පත් 7, FastMCP මෙවලම් 6 සහ FM-01..FM-04 ආරක්ෂක සජීවීව පරීක්ෂා කරන්න.",
      faultsTitle: "සජීවී දෝෂ-ඇතුළත් කිරීමේ ආරක්ෂක (FM-01 .. FM-04)",
      faultsSubtitle: "සෑම ආරක්ෂකයක්ම OpenTelemetry trace ID සහ SQLite WAL සමඟ ක්‍රියාත්මක වේ.",
      edgeTitle: "අත්සන් කළ අතථ්‍ය ESP32-S3 ස්පන්දනය සහ 2-තත්ත්ව Kalman පෙරහන",
      edgeSubtitle: "ESP32-S3 ස්ථිරාංගයට සමාන HTTPS/JSON + HMAC-SHA256 සංඥා සහ [h, dh/dt] අපගමනය.",
      sendPulseBtn: "අත්සන් කළ ESP32 ස්පන්දනය යවන්න",
      a2aTitle: "A2A v1.0 නියෝජිත කාඩ්පත් (ගොවි සමිති 6 + බේරුම්කරු)",
      mcpTitle: "සම්බන්ධිත FastMCP මෙවලම් නාමාවලිය (ellanga-hydrology-mcp)",
      auditTitle: "SQLite WAL විගණන ලොගය සහ OpenTelemetry Traces",
      refreshBtn: "සජීවී දත්ත යාවත්කාලීන කරන්න",
    },
    evals: {
      title: "පොදු ඇගයීම් මිණුම් දඬු සහ FAO-GIAHS ජීවමාන උරුම සිතියම",
      subtitle:
        "දිට්වා 45× සොරොව් භෞතික විද්‍යා සාක්ෂි, යල ජල ඉතිරිය, 32/32 දෝෂ ආරක්ෂක ලකුණු සහ එල්ලංගා පරිසර කලාප 5.",
      sluiceChartTitle: "දිට්වා සුළි කුණාටු 45× කුඩා සොරොව් භෞතික සාක්ෂිය (Ponrajah 1984)",
      sluiceChartSubtitle:
        "300 mm දිට්වා වැසි ජල ගලා ඒමට සාපේක්ෂව වැව් 6යේ පැය 24 උපරිම සොරොව් බැසයාමේ ප්‍රතිශතය.",
      yalaTitle: "2026 යල නියඟ ජල ඉතිරිය සහ බෙත්ම සාධාරණත්වය",
      faultScoreTitle: "දෝෂ ආරක්ෂක සමත්වීමේ ලකුණු පුවරුව (FM-01 .. FM-04)",
      tamilDriftTitle: "සාමාන්‍ය LLM එදිරිව එල්ලංගා ශ්‍රී ලංකා දෙමළ භාෂා නිරවද්‍යතාව",
      giahsTitle: "FAO-GIAHS ජීවමාන උරුමය · එල්ලංගා පරිසර කලාප 5",
      giahsSubtitle:
        "පුරාණ වැව් ගම්මාන කලාපයක කාර්යභාරය සහ එල්ලංගා ගණිතමය නීති පරීක්ෂා කිරීමට කාඩ්පතක් තෝරන්න.",
    },
  },
  ta: {
    brandTitle: "எல்லங்கா (Ellanga)",
    brandSubtitle: "திரப்பனை 6-குள தொடர் · IWMI RR-48 டிஜிட்டல் இரட்டை கண்காணிப்பு நிலையம்",
    liveSse: "நேரடி SSE",
    offlineCache: "இணையமில்லா Dexie சேமிப்பு",
    reconnecting: "மீண்டும் இணைகிறது",
    sandboxLabel: "காட்சிகள்",
    clockLabel: "மெய்நிகர் கடிகாரம்",
    langLabel: "மொழி",
    blackoutBtn: "பிணையத் துண்டிப்பை சோதிக்கவும்",
    blackoutActiveBtn: "பிணையத் துண்டிப்பு செயலில்",
    blackoutBannerTitle: "இணையமில்லா கிராம நுழைவாயில் செயலில் — வலையமைப்பு துண்டிக்கப்பட்டுள்ளது",
    blackoutBannerDetail:
      "Dexie IndexedDB சமீபத்திய குளத் தொடர் நிலை மற்றும் 18 தணிக்கை செய்யப்பட்ட எச்சரிக்கைகளை வழங்குகிறது. விவசாயி நீர்க்கசிவு அறிக்கைகள் வரிசையில் சேமிக்கப்பட்டு உள்ளூர் எச்சரிக்கை ஒலி பரிசோதிக்கப்படும்.",
    themeToDark: "இருள் தோற்றம்",
    themeToLight: "ஒளி தோற்றம்",
    outboxQueued: "வரிசையில் உள்ளது",
    scenarios: {
      cyclone_ditwah_72h: "டித்வா புயல் 72 மணி",
      aluth_divulwewa_seepage: "அலுத் திவுல்வெவ நீர்க்கசிவு",
      yala_2026_drought: "2026 சிறுபோகம் வறட்சி",
    },
    regimes: {
      maha_cyclone: "பெரும்போகம் புயல்",
      maha_moderate: "பெரும்போகம் உயர் நீர்மட்டம்",
      yala_drought: "சிறுபோகம் வறட்சி",
    },
    riskLevels: {
      nominal: "சாதாரணம்",
      watch: "கவனம்",
      warning: "எச்சரிக்கை",
      critical: "அதிஅபாயம்",
    },
    tabs: {
      command: "முகம் 1 · குளத் தொடர் கட்டளை இரட்டை",
      farmer: "முகம் 2 · விவசாயி குரல் & நீர்க்கசிவு PWA",
      resilience: "முகம் 3 · எட்ஜ், A2A/MCP & பாதுகாப்பு",
      evals: "முகம் 4 · பொது மதிப்பீடு & FAO-GIAHS",
    },
    glossary: {
      tank: "குளம்",
      bund: "குளக்கட்டு",
      sluice: "மதகு",
      spillway: "வான்",
      goviSamithiya: "கமக்காரர் அமைப்பு",
      gramaNiladhari: "கிராம உத்தியோகத்தர்",
      seepage: "நீர்க்கசிவு",
      yala: "சிறுபோகம் (பகிர்வு)",
      maha: "பெரும்போகம்",
    },
    farmer: {
      title: "விவசாயி குரல் மற்றும் குளக்கட்டு நீர்க்கசிவு PWA",
      subtitle:
        "கமக்காரர் அமைப்புத் தலைவர்கள் மற்றும் கிராம உத்தியோகத்தர்களுக்கான gemini-decision-1 மதிப்பீடு மற்றும் 20 வினாடிக்குள் தணிக்கை செய்யப்பட்ட எச்சரிக்கைகள்.",
      liveVoiceTitle: "Gemini 3.8 Live தற்காலிக குரல் & படப்பிடிப்பு அமர்வு",
      liveVoiceSubtitle:
        "முதன்மை API திறவுகோல் சேவையகத்தை விட்டு வெளியேறாது. இலங்கை தமிழ் நீர்ப்பாசனச் சொற்களுக்குப் பூட்டப்பட்ட ஒருமுறை டோக்கன் வழங்கப்படும்.",
      mintTokenBtn: "நேரடி டோக்கன் பெறுக",
      dictateBtn: "பேசிப் பதிவு செய்யுங்கள்",
      stopDictateBtn: "பதிவை நிறுத்துக",
      composerTitle: "குளக்கட்டு நீர்க்கசிவு ஆய்வு அறிக்கை (அலுத் திவுல்வெவ மாதிரி)",
      composerSubtitle:
        "சேறு கலந்த நீர்க்கசிவு அல்லது மதகு அருகில் அரிப்பை விவரித்து புகைப்படம் இணைக்கவும்.",
      tankLabel: "இலக்கு குளம்",
      transcriptLabel: "கள அவதானிப்புக் குறிப்பு (தமிழ் / சிங்களம் / ஆங்கிலம்)",
      photoLabel: "குளக்கட்டு / மதகு புகைப்படம் (விருப்பம்)",
      submitOnlineBtn: "நீர்க்கசிவு அபாய மதிப்பீட்டை இயக்கவும்",
      submitOfflineBtn: "Dexie வரிசையில் சேமித்து உள்ளூர் பாதுகாப்பைச் சோதிக்கவும்",
      presetsLabel: "விரைவு கள அறிக்கைகள்",
      presetAluth: "அலுத் திவுல்வெவ சேறு நீர்க்கசிவு",
      presetClearSeep: "தெளிவான நீர்க்கசிவு",
      presetBenign: "வழக்கமான பாதுகாப்பான ஆய்வு",
      rubricTitle: "gemini-decision-1 கட்டமைப்பு அபாய மதிப்பீடு",
      alertTitle: "தணிக்கை செய்யப்பட்ட 20 வினாடிக்குள் கிராம எச்சரிக்கைகள்",
      generateAlertBtn: "தணிக்கை எச்சரிக்கை உருவாக்கவும்",
      generateTtsBtn: "எச்சரிக்கை + குரல் (TTS)",
      playAudioBtn: "WAV ஒலிபரப்பைக் கேட்கவும்",
      leakTesterTitle: "இலங்கை தமிழ் மொழிப் பாதுகாப்பு & இந்தியத் தமிழ் தடுப்பு சோதனை",
      leakTesterSubtitle:
        "இந்தியத் தமிழ் சொல் கலப்பைத் தடுத்து குளம், குளக்கட்டு, வான், மதகு, கிராம உத்தியோகத்தர் சொற்களை உறுதிசெய்யுங்கள்.",
      runAuditBtn: "உரையைத் தணிக்கை செய்து சீரமைக்கவும்",
      outboxTitle: "Dexie 4 இணையமில்லா ஒத்திசைவு வரிசை",
      prebuiltTitle: "முன்-தணிக்கை செய்யப்பட்ட 18 இணையமில்லா எச்சரிக்கைகள் (Dexie)",
    },
    resilience: {
      title: "எட்ஜ் உணரிகள், A2A v1.0 / MCP & நேரடி தவறு-பாதுகாப்புக் கவசங்கள்",
      subtitle:
        "HMAC-SHA256 ESP32-S3 தரவுகள், 7 A2A முகவர் அட்டைகள், 6 FastMCP கருவிகள் மற்றும் FM-01..FM-04 கவசங்களை நேரடியாகச் சோதிக்கவும்.",
      faultsTitle: "நேரடி தவறு-உட்செலுத்துதல் பாதுகாப்புக் கவசங்கள் (FM-01 .. FM-04)",
      faultsSubtitle: "ஒவ்வொரு கவசமும் OpenTelemetry trace ID மற்றும் SQLite WAL பதிவேட்டுடன் செயல்படும்.",
      edgeTitle: "கையொப்பமிட்ட மெய்நிகர் ESP32-S3 துடிப்பு & 2-நிலை Kalman வடிகட்டி",
      edgeSubtitle: "ESP32-S3 மென்பொருளுக்கு ஒத்த HTTPS/JSON + HMAC-SHA256 கையொப்பம் மற்றும் [h, dh/dt] எச்சம்.",
      sendPulseBtn: "கையொப்பமிட்ட ESP32 துடிப்பை அனுப்பவும்",
      a2aTitle: "A2A v1.0 முகவர் அட்டைகள் (6 கமக்காரர் அமைப்பு + நடுவர்)",
      mcpTitle: "இணைக்கப்பட்ட FastMCP கருவிகள் (ellanga-hydrology-mcp)",
      auditTitle: "SQLite WAL தணிக்கைப் பதிவேடு & OpenTelemetry Traces",
      refreshBtn: "நேரடி தரவைப் புதுப்பிக்கவும்",
    },
    evals: {
      title: "பொது சரிபார்ப்பு அளவுகோல்கள் & FAO-GIAHS வாழும் பாரம்பரிய வரைபடம்",
      subtitle:
        "டித்வா 45× மதகு இயற்பியல் நிரூபணம், சிறுபோகம் நீர் சேமிப்பு, 32/32 கவச மதிப்பெண் மற்றும் 5 எல்லங்கா சூழலியல் மண்டலங்கள்.",
      sluiceChartTitle: "டித்வா புயல் 45× சிறிய மதகு இயற்பியல் நிரூபணம் (Ponrajah 1984)",
      sluiceChartSubtitle:
        "300 mm டித்வா புயல் நீரோட்டத்தில் 6 திரப்பனை குளங்களின் 24 மணி நேர அதிகபட்ச மதகு வெளியேற்ற விகிதம்.",
      yalaTitle: "2026 சிறுபோகம் வறட்சி நீர் சேமிப்பு & பகிர்வு சமத்துவம்",
      faultScoreTitle: "தவறு-பாதுகாப்பு கவச மதிப்பெண் (FM-01 .. FM-04)",
      tamilDriftTitle: "சாதாரண LLM vs எல்லங்கா இலங்கை தமிழ் மொழித் தணிக்கை",
      giahsTitle: "FAO-GIAHS வாழும் பாரம்பரியம் · 5 எல்லங்கா சூழலியல் மண்டலங்கள்",
      giahsSubtitle:
        "தொன்மையான குள-கிராம மண்டலத்தின் சூழலியல் பங்கு மற்றும் எல்லங்கா கணித விதிகளை அறிய அட்டையைத் தேர்ந்தெடுக்கவும்.",
    },
  },
};

export function getStrings(lang: AlertLang): EllangaStrings {
  return STRINGS[lang] ?? STRINGS.en;
}
