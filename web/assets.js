export const STEP_META = [
  { id: "step1", number: 1, title: "아침 먹기" },
  { id: "step2", number: 2, title: "세수·양치" },
  { id: "step3", number: 3, title: "옷 입기" },
  { id: "step4", number: 4, title: "가방 챙기기" },
];

export const FIXED_LOCATION = Object.freeze({
  id: "gangdong-sangil",
  name: "서울 강동구 상일동",
  lat: 37.5566,
  lon: 127.1654,
});

export const DAYCARE_SVG = `
<svg viewBox="0 0 116 96" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <!-- Soft rainbow behind daycare -->
  <path d="M18 46 A40 34 0 0 1 98 46" fill="none" stroke="#ff8a65" stroke-width="4.5" stroke-linecap="round"/>
  <path d="M24 46 A34 28 0 0 1 92 46" fill="none" stroke="#ffd54f" stroke-width="4.5" stroke-linecap="round"/>
  <path d="M30 46 A28 22 0 0 1 86 46" fill="none" stroke="#81d4fa" stroke-width="4.5" stroke-linecap="round"/>
  <!-- Lawn -->
  <ellipse cx="58" cy="87" rx="50" ry="6" fill="#aed581"/>
  <!-- Main cozy daycare building -->
  <rect x="20" y="42" width="76" height="42" rx="10" fill="#fff8e1" stroke="#6d4c41" stroke-width="3"/>
  <!-- Striped scalloped awning roof -->
  <path d="M12 44 Q18 28 28 28 H88 Q98 28 104 44 Z" fill="#4dd0e1" stroke="#6d4c41" stroke-width="3" stroke-linejoin="round"/>
  <path d="M30 28 L26 44 H42 L44 28 Z" fill="#ffffff" opacity="0.65"/>
  <path d="M58 28 L58 44 H74 L72 28 Z" fill="#ffffff" opacity="0.65"/>
  <path d="M86 28 L90 44 H104 L96 28 Z" fill="#ffab91" opacity="0.85"/>
  <!-- Signboard: 어린이집 -->
  <rect x="28" y="13" width="60" height="19" rx="9.5" fill="#fff59d" stroke="#6d4c41" stroke-width="2.5"/>
  <text x="58" y="26.5" text-anchor="middle" font-size="11.5" font-weight="700" fill="#5d4037">어린이집</text>
  <!-- Cute rounded windows with flower boxes -->
  <rect x="27" y="51" width="17" height="15" rx="4" fill="#b3e5fc" stroke="#6d4c41" stroke-width="2.4"/>
  <rect x="72" y="51" width="17" height="15" rx="4" fill="#b3e5fc" stroke="#6d4c41" stroke-width="2.4"/>
  <!-- Double arch door -->
  <path d="M49 84 V59 A9 9 0 0 1 67 59 V84 Z" fill="#ffb74d" stroke="#6d4c41" stroke-width="2.5"/>
  <line x1="58" y1="50" x2="58" y2="84" stroke="#6d4c41" stroke-width="2"/>
  <circle cx="55" cy="70" r="1.6" fill="#5d4037"/>
  <circle cx="61" cy="70" r="1.6" fill="#5d4037"/>
  <!-- Garden flowers -->
  <circle cx="15" cy="79" r="6" fill="#81c784" stroke="#558b2f" stroke-width="2"/>
  <circle cx="13" cy="75" r="2.6" fill="#ff80ab"/>
  <circle cx="101" cy="79" r="6" fill="#81c784" stroke="#558b2f" stroke-width="2"/>
  <circle cx="103" cy="75" r="2.6" fill="#ffd54f"/>
</svg>`;

export const STEP_ILLUSTRATIONS = {
  step1: `
  <svg viewBox="0 0 220 200" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <circle cx="110" cy="96" r="82" fill="#fff8e1"/>
    <!-- Hair back -->
    <ellipse cx="110" cy="64" rx="37" ry="34" fill="#5d4037"/>
    <!-- Ponytail puffs -->
    <circle cx="72" cy="54" r="12" fill="#5d4037"/>
    <circle cx="148" cy="54" r="12" fill="#5d4037"/>
    <circle cx="79" cy="50" r="4.5" fill="#ff7043"/>
    <circle cx="141" cy="50" r="4.5" fill="#ff7043"/>
    <!-- Body / Yellow shirt -->
    <path d="M82 104 Q110 96 138 104 L145 138 H75 Z" fill="#ffd54f" stroke="#5d4037" stroke-width="3" stroke-linejoin="round"/>
    <!-- Face -->
    <circle cx="110" cy="69" r="29" fill="#ffe0bd" stroke="#5d4037" stroke-width="3"/>
    <!-- Bangs -->
    <path d="M81 62 Q94 45 110 47 Q126 45 139 62 Q125 53 110 56 Q95 53 81 62 Z" fill="#5d4037"/>
    <!-- Eyes & blush -->
    <circle cx="98" cy="70" r="3.5" fill="#3e2723"/>
    <circle cx="122" cy="70" r="3.5" fill="#3e2723"/>
    <circle cx="97" cy="68.8" r="1.2" fill="#fff"/>
    <circle cx="121" cy="68.8" r="1.2" fill="#fff"/>
    <ellipse cx="90" cy="77" rx="5.5" ry="3.2" fill="#ff8a80" opacity="0.7"/>
    <ellipse cx="130" cy="77" rx="5.5" ry="3.2" fill="#ff8a80" opacity="0.7"/>
    <!-- Happy open mouth -->
    <path d="M104 80 Q110 88 116 80 Z" fill="#ff7043" stroke="#5d4037" stroke-width="2" stroke-linejoin="round"/>
    <!-- Arms holding spoon -->
    <path d="M83 112 Q74 124 89 128" fill="none" stroke="#ffe0bd" stroke-width="9" stroke-linecap="round"/>
    <path d="M137 112 Q146 124 130 124" fill="none" stroke="#ffe0bd" stroke-width="9" stroke-linecap="round"/>
    <path d="M132 103 L123 124" stroke="#b0bec5" stroke-width="4" stroke-linecap="round"/>
    <ellipse cx="133" cy="100" rx="6" ry="4" fill="#cfd8dc" stroke="#5d4037" stroke-width="2"/>
    <!-- Table -->
    <rect x="28" y="132" width="164" height="14" rx="5" fill="#d7a86e" stroke="#5d4037" stroke-width="3"/>
    <rect x="44" y="146" width="10" height="34" rx="3" fill="#b8844c" stroke="#5d4037" stroke-width="2.5"/>
    <rect x="166" y="146" width="10" height="34" rx="3" fill="#b8844c" stroke="#5d4037" stroke-width="2.5"/>
    <!-- Rice & soup bowls -->
    <path d="M68 122 H102 A17 15 0 0 1 68 122 Z" fill="#ffffff" stroke="#5d4037" stroke-width="2.5"/>
    <path d="M72 122 Q85 110 98 122 Z" fill="#fffde7" stroke="#5d4037" stroke-width="2"/>
    <path d="M114 123 H150 A18 14 0 0 1 114 123 Z" fill="#ffcc80" stroke="#5d4037" stroke-width="2.5"/>
    <ellipse cx="132" cy="123" rx="15" ry="3.5" fill="#ff8a65"/>
    <!-- Cup -->
    <rect x="158" y="114" width="16" height="18" rx="3" fill="#81d4fa" stroke="#5d4037" stroke-width="2.5"/>
    <!-- Steam -->
    <path d="M126 108 Q123 101 127 96" stroke="#ffab91" stroke-width="2.5" stroke-linecap="round" fill="none"/>
    <path d="M138 108 Q141 101 137 96" stroke="#ffab91" stroke-width="2.5" stroke-linecap="round" fill="none"/>
  </svg>`,

  step2: `
  <svg viewBox="0 0 220 200" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <circle cx="110" cy="96" r="82" fill="#e1f5fe"/>
    <!-- Sparkles & bubbles -->
    <circle cx="48" cy="70" r="7" fill="#fff" stroke="#4fc3f7" stroke-width="2.5"/>
    <circle cx="62" cy="54" r="4.5" fill="#fff" stroke="#4fc3f7" stroke-width="2"/>
    <circle cx="168" cy="64" r="8" fill="#fff" stroke="#4fc3f7" stroke-width="2.5"/>
    <path d="M164 95 L167 87 L170 95 L178 98 L170 101 L167 109 L164 101 L156 98 Z" fill="#ffd54f"/>
    <!-- Hair & head -->
    <ellipse cx="110" cy="64" rx="37" ry="34" fill="#5d4037"/>
    <circle cx="72" cy="54" r="12" fill="#5d4037"/>
    <circle cx="148" cy="54" r="12" fill="#5d4037"/>
    <circle cx="79" cy="50" r="4.5" fill="#4fc3f7"/>
    <circle cx="141" cy="50" r="4.5" fill="#4fc3f7"/>
    <path d="M84 102 Q110 95 136 102 L141 136 H79 Z" fill="#fff59d" stroke="#5d4037" stroke-width="3"/>
    <circle cx="110" cy="69" r="29" fill="#ffe0bd" stroke="#5d4037" stroke-width="3"/>
    <path d="M81 62 Q94 45 110 47 Q126 45 139 62 Q125 53 110 56 Q95 53 81 62 Z" fill="#5d4037"/>
    <!-- Happy squinting eyes -->
    <path d="M93 69 Q98 63 103 69" stroke="#3e2723" stroke-width="3" stroke-linecap="round" fill="none"/>
    <path d="M117 69 Q122 63 127 69" stroke="#3e2723" stroke-width="3" stroke-linecap="round" fill="none"/>
    <ellipse cx="90" cy="77" rx="5.5" ry="3.2" fill="#ff8a80" opacity="0.7"/>
    <ellipse cx="130" cy="77" rx="5.5" ry="3.2" fill="#ff8a80" opacity="0.7"/>
    <!-- Toothpaste foam smile -->
    <ellipse cx="110" cy="83" rx="11" ry="6" fill="#ffffff" stroke="#5d4037" stroke-width="2"/>
    <!-- Toothbrush -->
    <path d="M112 84 L145 96" stroke="#29b6f6" stroke-width="6" stroke-linecap="round"/>
    <rect x="103" y="79" width="13" height="6" rx="2" fill="#ffffff" stroke="#5d4037" stroke-width="1.8"/>
    <path d="M136 108 Q148 102 142 96" fill="none" stroke="#ffe0bd" stroke-width="9" stroke-linecap="round"/>
    <!-- Washbasin -->
    <path d="M55 132 H165 A55 40 0 0 1 55 132 Z" fill="#ffffff" stroke="#5d4037" stroke-width="3"/>
    <ellipse cx="110" cy="132" rx="55" ry="9" fill="#b3e5fc" stroke="#5d4037" stroke-width="3"/>
    <!-- Cup on rim -->
    <rect x="148" y="114" width="18" height="20" rx="4" fill="#4fc3f7" stroke="#5d4037" stroke-width="2.5"/>
    <rect x="98" y="168" width="24" height="16" fill="#e1f5fe" stroke="#5d4037" stroke-width="3"/>
  </svg>`,

  step3: `
  <svg viewBox="0 0 220 200" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <circle cx="110" cy="96" r="82" fill="#f3e5f5"/>
    <!-- Neat folded clothes on floor -->
    <rect x="42" y="148" width="46" height="16" rx="6" fill="#81d4fa" stroke="#5d4037" stroke-width="2.5"/>
    <rect x="46" y="138" width="40" height="13" rx="5" fill="#ffab91" stroke="#5d4037" stroke-width="2.5"/>
    <rect x="136" y="146" width="46" height="18" rx="6" fill="#a5d6a7" stroke="#5d4037" stroke-width="2.5"/>
    <!-- Girl -->
    <ellipse cx="110" cy="54" rx="35" ry="31" fill="#5d4037"/>
    <circle cx="74" cy="46" r="11" fill="#5d4037"/>
    <circle cx="146" cy="46" r="11" fill="#5d4037"/>
    <circle cx="80" cy="42" r="4" fill="#ab47bc"/>
    <circle cx="140" cy="42" r="4" fill="#ab47bc"/>
    <!-- Skirt / legs -->
    <path d="M95 140 V168 M125 140 V168" stroke="#ffe0bd" stroke-width="10" stroke-linecap="round"/>
    <path d="M84 128 H136 L142 146 H78 Z" fill="#3f51b5" stroke="#5d4037" stroke-width="3" stroke-linejoin="round"/>
    <!-- Putting on bright yellow top -->
    <path d="M72 98 L85 88 H135 L154 102 L145 116 L134 108 V130 H86 V108 L76 116 Z" fill="#ffd54f" stroke="#5d4037" stroke-width="3" stroke-linejoin="round"/>
    <!-- Raised arms -->
    <path d="M76 105 Q64 94 74 86" fill="none" stroke="#ffe0bd" stroke-width="9" stroke-linecap="round"/>
    <path d="M145 105 Q158 94 148 86" fill="none" stroke="#ffe0bd" stroke-width="9" stroke-linecap="round"/>
    <!-- Face -->
    <circle cx="110" cy="60" r="27" fill="#ffe0bd" stroke="#5d4037" stroke-width="3"/>
    <path d="M83 54 Q95 39 110 41 Q125 39 137 54 Q124 46 110 48 Q96 46 83 54 Z" fill="#5d4037"/>
    <circle cx="99" cy="62" r="3.3" fill="#3e2723"/>
    <circle cx="121" cy="62" r="3.3" fill="#3e2723"/>
    <ellipse cx="92" cy="68" rx="5" ry="3" fill="#ff8a80" opacity="0.7"/>
    <ellipse cx="128" cy="68" rx="5" ry="3" fill="#ff8a80" opacity="0.7"/>
    <path d="M104 72 Q110 78 116 72" stroke="#5d4037" stroke-width="2.5" stroke-linecap="round" fill="none"/>
    <!-- Sparkles -->
    <path d="M162 62 L165 56 L168 62 L174 65 L168 68 L165 74 L162 68 L156 65 Z" fill="#ffd54f"/>
  </svg>`,

  step4: `
  <svg viewBox="0 0 220 200" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <circle cx="110" cy="96" r="82" fill="#e8f5e9"/>
    <!-- Backpack straps & bag behind -->
    <rect x="76" y="92" width="68" height="46" rx="16" fill="#ffca28" stroke="#5d4037" stroke-width="3"/>
    <rect x="88" y="108" width="44" height="22" rx="8" fill="#ffb300" stroke="#5d4037" stroke-width="2.5"/>
    <!-- Legs & shoes -->
    <path d="M98 142 V168 M122 142 V168" stroke="#ffe0bd" stroke-width="10" stroke-linecap="round"/>
    <ellipse cx="95" cy="172" rx="10" ry="5.5" fill="#ff7043" stroke="#5d4037" stroke-width="2.5"/>
    <ellipse cx="125" cy="172" rx="10" ry="5.5" fill="#ff7043" stroke="#5d4037" stroke-width="2.5"/>
    <!-- Hair -->
    <ellipse cx="110" cy="56" rx="35" ry="32" fill="#5d4037"/>
    <circle cx="74" cy="48" r="11" fill="#5d4037"/>
    <circle cx="146" cy="48" r="11" fill="#5d4037"/>
    <circle cx="80" cy="44" r="4" fill="#66bb6a"/>
    <circle cx="140" cy="44" r="4" fill="#66bb6a"/>
    <!-- Outfit -->
    <path d="M88 92 H132 L138 130 H82 Z" fill="#fff176" stroke="#5d4037" stroke-width="3"/>
    <path d="M83 128 H137 L142 145 H78 Z" fill="#42a5f5" stroke="#5d4037" stroke-width="3" stroke-linejoin="round"/>
    <!-- Backpack straps over shoulders -->
    <path d="M94 92 V126 M126 92 V126" stroke="#ff9800" stroke-width="6" stroke-linecap="round"/>
    <!-- Waving arm -->
    <path d="M133 98 Q154 84 156 64" fill="none" stroke="#ffe0bd" stroke-width="10" stroke-linecap="round"/>
    <circle cx="157" cy="62" r="6" fill="#ffe0bd" stroke="#5d4037" stroke-width="2.5"/>
    <path d="M87 98 Q74 114 78 124" fill="none" stroke="#ffe0bd" stroke-width="10" stroke-linecap="round"/>
    <!-- Face -->
    <circle cx="110" cy="61" r="28" fill="#ffe0bd" stroke="#5d4037" stroke-width="3"/>
    <path d="M82 55 Q95 40 110 42 Q125 40 138 55 Q124 47 110 49 Q96 47 82 55 Z" fill="#5d4037"/>
    <circle cx="99" cy="63" r="3.4" fill="#3e2723"/>
    <circle cx="121" cy="63" r="3.4" fill="#3e2723"/>
    <circle cx="98" cy="61.8" r="1.1" fill="#fff"/>
    <circle cx="120" cy="61.8" r="1.1" fill="#fff"/>
    <ellipse cx="91" cy="70" rx="5" ry="3" fill="#ff8a80" opacity="0.7"/>
    <ellipse cx="129" cy="70" rx="5" ry="3" fill="#ff8a80" opacity="0.7"/>
    <path d="M103 73 Q110 81 117 73 Z" fill="#ff7043" stroke="#5d4037" stroke-width="2"/>
    <!-- Cheer lines -->
    <path d="M167 52 L175 46 M170 62 L179 62" stroke="#66bb6a" stroke-width="3" stroke-linecap="round"/>
  </svg>`,
};

const BABYSHARK_MASCOT_SVG = `
<svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <!-- Dorsal & side fins -->
  <path d="M52 24 Q60 4 74 26 Z" fill="#fdd835" stroke="#5d4037" stroke-width="3.5" stroke-linejoin="round"/>
  <path d="M16 66 Q4 56 14 82 Z" fill="#fdd835" stroke="#5d4037" stroke-width="3.5" stroke-linejoin="round"/>
  <path d="M104 66 Q116 56 106 82 Z" fill="#fdd835" stroke="#5d4037" stroke-width="3.5" stroke-linejoin="round"/>
  <!-- Round shark body -->
  <ellipse cx="60" cy="66" rx="44" ry="38" fill="#ffeb3b" stroke="#5d4037" stroke-width="3.5"/>
  <!-- White belly -->
  <path d="M24 72 Q60 58 96 72 Q92 98 60 100 Q28 98 24 72 Z" fill="#ffffff" stroke="#5d4037" stroke-width="2.5"/>
  <!-- Big sparkly eyes -->
  <circle cx="43" cy="54" r="8" fill="#ffffff" stroke="#5d4037" stroke-width="2.5"/>
  <circle cx="77" cy="54" r="8" fill="#ffffff" stroke="#5d4037" stroke-width="2.5"/>
  <circle cx="44" cy="54" r="4.5" fill="#263238"/>
  <circle cx="76" cy="54" r="4.5" fill="#263238"/>
  <circle cx="42.5" cy="52" r="1.8" fill="#ffffff"/>
  <circle cx="74.5" cy="52" r="1.8" fill="#ffffff"/>
  <!-- Rosy cheeks -->
  <ellipse cx="30" cy="64" rx="6" ry="3.5" fill="#ff8a80" opacity="0.75"/>
  <ellipse cx="90" cy="64" rx="6" ry="3.5" fill="#ff8a80" opacity="0.75"/>
  <!-- Cute smiling mouth with tiny triangle teeth -->
  <path d="M40 72 Q60 90 80 72 Q60 76 40 72 Z" fill="#ff7043" stroke="#5d4037" stroke-width="2.5" stroke-linejoin="round"/>
  <path d="M47 74 L51 79 L55 75 L60 80 L65 75 L69 79 L73 74" fill="#ffffff"/>
</svg>`;

const BABYSHARK_STAMP_SVG = `
<svg viewBox="0 0 180 180" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <circle cx="90" cy="90" r="82" fill="#fff9c4" stroke="#875500" stroke-width="7"/>
  <circle cx="90" cy="90" r="71" fill="none" stroke="#ff7043" stroke-width="3.5" stroke-dasharray="9 6"/>
  <g transform="translate(36, 16) scale(0.9)">
    ${BABYSHARK_MASCOT_SVG}
  </g>
  <rect x="20" y="118" width="140" height="34" rx="17" fill="#875500" stroke="#ffffff" stroke-width="3"/>
  <text x="90" y="140" text-anchor="middle" font-size="20" font-weight="700" fill="#ffffff">참 잘했어요! 쾅!</text>
</svg>`;

const PORORO_MASCOT_SVG = `
<svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <!-- Little blue penguin ears/hat flaps -->
  <path d="M22 50 Q12 64 20 82 L30 74 Z" fill="#c67c2c" stroke="#4e342e" stroke-width="3"/>
  <path d="M98 50 Q108 64 100 82 L90 74 Z" fill="#c67c2c" stroke="#4e342e" stroke-width="3"/>
  <!-- Head base -->
  <ellipse cx="60" cy="66" rx="41" ry="38" fill="#1e88e5" stroke="#37474f" stroke-width="3.5"/>
  <!-- White penguin face patch -->
  <path d="M27 64 Q36 44 60 50 Q84 44 93 64 Q95 95 60 98 Q25 95 27 64 Z" fill="#ffffff"/>
  <!-- Aviator helmet -->
  <path d="M21 56 Q22 18 60 16 Q98 18 99 56 Q80 42 60 44 Q40 42 21 56 Z" fill="#d88c3a" stroke="#4e342e" stroke-width="3.5"/>
  <rect x="52" y="14" width="16" height="10" rx="4" fill="#ffb74d" stroke="#4e342e" stroke-width="2.5"/>
  <!-- Orange-rimmed round goggles -->
  <line x1="21" y1="50" x2="99" y2="50" stroke="#4e342e" stroke-width="4"/>
  <circle cx="43" cy="52" r="14.5" fill="#fffde7" stroke="#ff7043" stroke-width="5"/>
  <circle cx="77" cy="52" r="14.5" fill="#fffde7" stroke="#ff7043" stroke-width="5"/>
  <!-- Eyes -->
  <circle cx="45" cy="52" r="4.8" fill="#212121"/>
  <circle cx="75" cy="52" r="4.8" fill="#212121"/>
  <circle cx="43.5" cy="50" r="1.8" fill="#ffffff"/>
  <circle cx="73.5" cy="50" r="1.8" fill="#ffffff"/>
  <!-- Rosy cheeks -->
  <ellipse cx="31" cy="71" rx="6" ry="3.5" fill="#ff8a80" opacity="0.75"/>
  <ellipse cx="89" cy="71" rx="6" ry="3.5" fill="#ff8a80" opacity="0.75"/>
  <!-- Orange beak -->
  <ellipse cx="60" cy="69" rx="11" ry="7" fill="#ffa726" stroke="#4e342e" stroke-width="2.8"/>
  <path d="M51 70 Q60 76 69 70" fill="none" stroke="#4e342e" stroke-width="2.2" stroke-linecap="round"/>
  <!-- Happy smile -->
  <path d="M53 81 Q60 88 67 81" fill="none" stroke="#4e342e" stroke-width="2.5" stroke-linecap="round"/>
</svg>`;

const PORORO_STAMP_SVG = `
<svg viewBox="0 0 180 180" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <circle cx="90" cy="90" r="82" fill="#e3f2fd" stroke="#1e88e5" stroke-width="7"/>
  <circle cx="90" cy="90" r="71" fill="none" stroke="#ff7043" stroke-width="3.5" stroke-dasharray="9 6"/>
  <g transform="translate(36, 14) scale(0.9)">
    ${PORORO_MASCOT_SVG}
  </g>
  <rect x="20" y="118" width="140" height="34" rx="17" fill="#ff7043" stroke="#ffffff" stroke-width="3"/>
  <text x="90" y="140" text-anchor="middle" font-size="20" font-weight="700" fill="#ffffff">대장 도장 쾅!</text>
</svg>`;

const TAYO_BUS_SVG = `
<svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <rect x="18" y="23" width="84" height="67" rx="17" fill="#0755ba" stroke="#10365e" stroke-width="4"/>
  <rect x="29" y="33" width="62" height="28" rx="6" fill="#e7f2ff"/>
  <path d="M60 35v24" stroke="#0755ba" stroke-width="4"/>
  <path d="M22 69h76" stroke="#b6d4ff" stroke-width="5"/>
  <rect x="28" y="77" width="15" height="7" rx="3.5" fill="#ffdc67"/>
  <rect x="77" y="77" width="15" height="7" rx="3.5" fill="#ffdc67"/>
  <rect x="28" y="87" width="17" height="12" rx="4" fill="#10365e"/>
  <rect x="75" y="87" width="17" height="12" rx="4" fill="#10365e"/>
</svg>`;

const TAYO_STAMP_SVG = `
<svg viewBox="0 0 180 180" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <circle cx="90" cy="90" r="82" fill="#e7f2ff" stroke="#0755ba" stroke-width="7"/>
  <circle cx="90" cy="90" r="71" fill="none" stroke="#417bc4" stroke-width="3.5" stroke-dasharray="9 6"/>
  <g transform="translate(36, 15) scale(.9)">${TAYO_BUS_SVG}</g>
  <rect x="24" y="118" width="132" height="34" rx="17" fill="#0755ba" stroke="#fff" stroke-width="3"/>
  <text x="90" y="141" text-anchor="middle" font-size="20" font-weight="700" fill="#fff">출발 도장!</text>
</svg>`;

const NUMBERBLOCKS_TILES_SVG = `
  <rect x="12" y="12" width="44" height="44" rx="9" fill="#b92846"/>
  <rect x="64" y="12" width="44" height="44" rx="9" fill="#ffcd57"/>
  <rect x="12" y="64" width="44" height="44" rx="9" fill="#176949"/>
  <rect x="64" y="64" width="44" height="44" rx="9" fill="#3557af"/>
  <g font-family="sans-serif" font-size="30" font-weight="700" text-anchor="middle" fill="#fff">
    <text x="34" y="45">1</text>
    <text x="86" y="45" fill="#3e290f">2</text>
    <text x="34" y="97">3</text>
    <text x="86" y="97">4</text>
  </g>`;

const NUMBERBLOCKS_MASCOT_SVG = `
<svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  ${NUMBERBLOCKS_TILES_SVG}
</svg>`;

const NUMBERBLOCKS_STAMP_SVG = `
<svg viewBox="0 0 180 180" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <circle cx="90" cy="90" r="82" fill="#fff5e6" stroke="#a92342" stroke-width="7"/>
  <circle cx="90" cy="90" r="71" fill="none" stroke="#b92846" stroke-width="3.5" stroke-dasharray="7 6"/>
  <g transform="translate(36, 16) scale(.9)">${NUMBERBLOCKS_TILES_SVG}</g>
  <rect x="21" y="118" width="138" height="34" rx="17" fill="#a92342" stroke="#fff" stroke-width="3"/>
  <text x="90" y="141" text-anchor="middle" font-size="19" font-weight="700" fill="#fff">숫자 도장!</text>
</svg>`;

const NUMBERBLOCKS610_TILES_SVG = `
  <rect x="12" y="12" width="44" height="44" rx="9" fill="#622da8"/>
  <rect x="64" y="12" width="44" height="44" rx="9" fill="#c2185b"/>
  <rect x="12" y="64" width="44" height="44" rx="9" fill="#546e7a"/>
  <rect x="64" y="64" width="44" height="44" rx="9" fill="#ffffff" stroke="#b92846" stroke-width="3"/>
  <g font-family="sans-serif" font-size="28" font-weight="700" text-anchor="middle" fill="#fff">
    <text x="34" y="44">6</text>
    <text x="86" y="44">8</text>
    <text x="34" y="96">9</text>
    <text x="86" y="96" font-size="25" fill="#b92846">10</text>
  </g>`;

const NUMBERBLOCKS610_MASCOT_SVG = `
<svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  ${NUMBERBLOCKS610_TILES_SVG}
</svg>`;

const NUMBERBLOCKS610_STAMP_SVG = `
<svg viewBox="0 0 180 180" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <circle cx="90" cy="90" r="82" fill="#f6f1ff" stroke="#622da8" stroke-width="7"/>
  <circle cx="90" cy="90" r="71" fill="none" stroke="#7b3ec4" stroke-width="3.5" stroke-dasharray="7 6"/>
  <g transform="translate(36, 16) scale(.9)">${NUMBERBLOCKS610_TILES_SVG}</g>
  <rect x="21" y="118" width="138" height="34" rx="17" fill="#622da8" stroke="#fff" stroke-width="3"/>
  <text x="90" y="141" text-anchor="middle" font-size="19" font-weight="700" fill="#fff">숫자 도장!</text>
</svg>`;

const CARBOT_ROBOT_SVG = `
  <line x1="60" y1="12" x2="60" y2="26" stroke="#7c240c" stroke-width="4" stroke-linecap="round"/>
  <circle cx="60" cy="11" r="6" fill="#ffb300" stroke="#7c240c" stroke-width="3"/>
  <rect x="24" y="26" width="72" height="50" rx="14" fill="#d84315" stroke="#7c240c" stroke-width="4"/>
  <rect x="14" y="40" width="10" height="22" rx="4" fill="#1b6ca8" stroke="#10365e" stroke-width="3"/>
  <rect x="96" y="40" width="10" height="22" rx="4" fill="#1b6ca8" stroke="#10365e" stroke-width="3"/>
  <rect x="34" y="37" width="52" height="24" rx="8" fill="#e6f4ff" stroke="#10365e" stroke-width="3"/>
  <circle cx="48" cy="49" r="5" fill="#10365e"/>
  <circle cx="72" cy="49" r="5" fill="#10365e"/>
  <circle cx="46.5" cy="47.5" r="1.8" fill="#ffffff"/>
  <circle cx="70.5" cy="47.5" r="1.8" fill="#ffffff"/>
  <path d="M51 66 Q60 72 69 66" fill="none" stroke="#fff3e0" stroke-width="3" stroke-linecap="round"/>
  <rect x="29" y="79" width="62" height="28" rx="10" fill="#1b6ca8" stroke="#10365e" stroke-width="4"/>
  <polygon points="60,84 63.5,91 71,92 65.5,97 67,104 60,100.5 53,104 54.5,97 49,92 56.5,91" fill="#ffd54f" stroke="#7c240c" stroke-width="1.8"/>`;

const CARBOT_MASCOT_SVG = `
<svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  ${CARBOT_ROBOT_SVG}
</svg>`;

const CARBOT_STAMP_SVG = `
<svg viewBox="0 0 180 180" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <circle cx="90" cy="90" r="82" fill="#fff3ed" stroke="#c83e14" stroke-width="7"/>
  <circle cx="90" cy="90" r="71" fill="none" stroke="#1b6ca8" stroke-width="3.5" stroke-dasharray="8 6"/>
  <g transform="translate(36, 15) scale(.9)">${CARBOT_ROBOT_SVG}</g>
  <rect x="24" y="118" width="132" height="34" rx="17" fill="#c83e14" stroke="#fff" stroke-width="3"/>
  <text x="90" y="141" text-anchor="middle" font-size="20" font-weight="700" fill="#fff">출동 도장!</text>
</svg>`;

export const THEMES = {
  babyshark: {
    id: "babyshark",
    name: "아기상어",
    badge: "🦈 아기상어",
    themeColor: "#ffeb3b",
    mascotSvg: BABYSHARK_MASCOT_SVG,
    stampSvg: BABYSHARK_STAMP_SVG,
    stampTitle: "참 잘했어요! 쾅!",
  },
  pororo: {
    id: "pororo",
    name: "뽀로로",
    badge: "🐧 뽀로로",
    themeColor: "#1e88e5",
    mascotSvg: PORORO_MASCOT_SVG,
    stampSvg: PORORO_STAMP_SVG,
    stampTitle: "대장 도장 쾅!",
  },
  tayo: {
    id: "tayo",
    name: "타요 친구들",
    badge: "🚌 타요 친구들",
    themeColor: "#0755ba",
    mascotSvg: TAYO_BUS_SVG,
    stampSvg: TAYO_STAMP_SVG,
    stampTitle: "출발 도장!",
    preferThemeMedia: true,
  },
  numberblocks: {
    id: "numberblocks",
    name: "넘버블록스 1~5",
    badge: "🔢 넘버블록스 1~5",
    themeColor: "#a92342",
    mascotSvg: NUMBERBLOCKS_MASCOT_SVG,
    stampSvg: NUMBERBLOCKS_STAMP_SVG,
    stampTitle: "숫자 도장!",
    preferThemeMedia: true,
  },
  numberblocks610: {
    id: "numberblocks610",
    name: "넘버블록스 6~10",
    badge: "🔢 넘버블록스 6~10",
    themeColor: "#622da8",
    mascotSvg: NUMBERBLOCKS610_MASCOT_SVG,
    stampSvg: NUMBERBLOCKS610_STAMP_SVG,
    stampTitle: "숫자 도장!",
    preferThemeMedia: true,
  },
  carbot: {
    id: "carbot",
    name: "카봇",
    badge: "🤖 카봇",
    themeColor: "#c83e14",
    mascotSvg: CARBOT_MASCOT_SVG,
    stampSvg: CARBOT_STAMP_SVG,
    stampTitle: "출동 도장!",
    preferThemeMedia: true,
  },
};
