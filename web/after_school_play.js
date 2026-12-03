import { advanceAfterSchoolPlay, readAfterSchoolPlay } from "./routine_store.js?release=v29";

// Four illustrated, concrete nouns per theme for a short daily look-and-name activity.
const THEMES = [
  ["과일", "🍎 사과", "🍌 바나나", "🍓 딸기", "🍇 포도"],
  ["여름 과일", "🍉 수박", "🍑 복숭아", "🍒 체리", "🍍 파인애플"],
  ["채소", "🥕 당근", "🥒 오이", "🥔 감자", "🌽 옥수수"],
  ["꽃", "🌷 튤립", "🌻 해바라기", "🌹 장미", "🌸 벚꽃"],
  ["탈것", "🚌 버스", "🚆 기차", "🚲 자전거", "✈️ 비행기"],
  ["일하는 차", "🚒 소방차", "🚑 구급차", "🚓 경찰차", "🚜 트랙터"],
  ["옷", "👕 티셔츠", "👖 바지", "👗 원피스", "🧦 양말"],
  ["외출 준비", "👟 운동화", "🧢 모자", "🎒 가방", "☂️ 우산"],
  ["겨울 옷", "🧤 장갑", "🧣 목도리", "🧥 코트", "🥾 부츠"],
  ["밥상", "🍚 밥", "🥚 달걀", "🍞 식빵", "🥛 우유"],
  ["간식", "🍪 쿠키", "🍿 팝콘", "🍦 아이스크림", "🧁 컵케이크"],
  ["주방", "🥄 숟가락", "🍴 포크와 나이프", "🥣 그릇", "🍳 프라이팬"],
  ["씻을 때", "🪥 칫솔", "🧼 비누", "🛁 욕조", "🚿 샤워기"],
  ["집 안", "🛏️ 침대", "🪑 의자", "🚪 문", "🪟 창문"],
  ["놀이터", "🛝 미끄럼틀", "⚽ 축구공", "🪁 연", "🫧 비눗방울"],
  ["장난감", "🧸 곰 인형", "🧩 퍼즐", "🎈 풍선", "🎲 주사위"],
  ["만들기", "✏️ 연필", "🖍️ 크레파스", "✂️ 가위", "🎨 팔레트"],
  ["동물 친구", "🐶 강아지", "🐱 고양이", "🐰 토끼", "🐹 햄스터"],
  ["농장 동물", "🐄 소", "🐷 돼지", "🐑 양", "🐔 닭"],
  ["동물원", "🐘 코끼리", "🦒 기린", "🦁 사자", "🦓 얼룩말"],
  ["물속 친구", "🐟 물고기", "🐙 문어", "🐢 거북이", "🦀 게"],
  ["작은 생물", "🦋 나비", "🐝 벌", "🐜 개미", "🐌 달팽이"],
  ["날씨", "☀️ 해", "☁️ 구름", "🌈 무지개", "❄️ 눈"],
  ["몸", "👁️ 눈", "👂 귀", "👃 코", "✋ 손"],
  ["음악", "🥁 북", "🎹 피아노", "🎸 기타", "🎤 마이크"],
  ["밤하늘", "🌙 달", "⭐ 별", "🚀 로켓", "🌠 별똥별"],
];

const SMALL = [1, 2, 3, 4, 5];
const LARGE = [6, 7, 8, 9, 10];

function dailyItem(items, day, salt) {
  const round = Math.floor(day / items.length);
  const index = day - round * items.length;
  function shuffled(cycle) {
    const result = items.slice();
    let seed = (Math.imul(cycle + 1, 0x9e3779b1) + salt) >>> 0;
    for (let end = result.length - 1; end > 0; end -= 1) {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      const pick = seed % (end + 1);
      [result[end], result[pick]] = [result[pick], result[end]];
    }
    return result;
  }
  const itemsToday = shuffled(round);
  if (itemsToday[0] === shuffled(round - 1).at(-1)) {
    [itemsToday[0], itemsToday[1]] = [itemsToday[1], itemsToday[0]];
  }
  return itemsToday[index];
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  if (text) node.textContent = text;
  return node;
}

export function createAfterSchoolPlay(root, { unlockSound, playSound }) {
  let day;
  let pending = Promise.resolve();

  function announce(text) {
    root.querySelector("[role=status]").textContent = text;
  }

  function animate(node, className) {
    node.classList.remove(className);
    // Restart the short touch feedback even when taps arrive close together.
    void node.offsetWidth;
    node.classList.add(className);
  }

  function render(dayKey) {
    if (day === dayKey) return;
    day = dayKey;
    const dayNumber = Math.floor(Date.parse(dayKey + "T00:00:00Z") / 86_400_000);
    const goals = [dailyItem(SMALL, dayNumber, 13), dailyItem(LARGE, dayNumber, 83)];
    const [theme, ...words] = dailyItem(THEMES, dayNumber, 63);
    let counts = [0, 0];
    const counters = element("div", "play-counters");
    const wordGroup = element("div", "play-words");
    const themeLabel = element("h2", "play-theme", theme);
    const wordList = element("div", "play-word-list");
    const status = element("div", "after-school-live");
    status.setAttribute("role", "status");
    let touchedWord;

    const refreshCards = goals.map((goal, index) => {
      const card = element("button", "play-number");
      card.type = "button";
      card.dataset.goal = String(goal);
      const numeral = element("span", "play-numeral", String(goal));
      const dots = element("span", "play-dots");
      const filledDots = Array.from({ length: goal }, () => element("span", "play-dot"));
      dots.append(...filledDots);
      const reward = element("span", "play-reward", "★ 다시 세기");
      card.append(numeral, dots, reward);
      counters.append(card);

      function refresh() {
        const count = counts[index];
        const complete = count === goal;
        card.dataset.count = String(count);
        card.toggleAttribute("data-complete", complete);
        reward.hidden = !complete;
        reward.textContent = "★ 다시 세기";
        filledDots.forEach((dot, position) => dot.toggleAttribute("data-filled", position < count));
        card.setAttribute("aria-label", complete ? goal + "개 세기 완료, 다시 세기"
          : goal + "개 세기, " + count + "개 채움");
      }

      card.addEventListener("click", () => {
        unlockSound();
        pending = pending.then(async () => {
          if (day !== dayKey) return;
          try {
            counts = await advanceAfterSchoolPlay(dayKey, goals, index);
          } catch {
            if (day !== dayKey || root.hidden) return;
            reward.textContent = "다시 눌러요";
            reward.hidden = false;
            announce("저장하지 못했어요. 다시 눌러요.");
            return;
          }
          if (day !== dayKey) return;
          const count = counts[index];
          card.classList.remove("play-celebrate");
          refreshCards.forEach(refreshCard => refreshCard());
          if (root.hidden) return;
          if (count === 0) {
            animate(card, "play-touch");
            announce(goal + "개 다시 세기");
            playSound("reset");
          } else {
            animate(filledDots[count - 1], "play-touch");
            if (count === goal) animate(card, "play-celebrate");
            announce(count === goal ? goal + "개 다 셌어요!" : count + "개");
            playSound(count === goal ? "win" : "count", count);
          }
        });
      });

      return refresh;
    });

    for (const entry of words) {
      const split = entry.indexOf(" ");
      const word = entry.slice(split + 1);
      const button = element("button", "play-word");
      button.type = "button";
      const picture = element("span", "play-picture", entry.slice(0, split));
      const sparkle = element("span", "play-sparkle", "✦");
      picture.setAttribute("aria-hidden", "true");
      sparkle.setAttribute("aria-hidden", "true");
      button.append(picture, element("span", "play-word-name", word), sparkle);
      button.addEventListener("click", () => {
        touchedWord?.classList.remove("play-word-touched");
        touchedWord = button;
        animate(button, "play-word-touched");
        playSound("word");
      });
      wordList.append(button);
    }
    wordGroup.append(themeLabel, wordList);
    root.replaceChildren(counters, wordGroup, status);
    refreshCards.forEach(refresh => refresh());
    pending = pending.then(async () => {
      if (day !== dayKey) return;
      try {
        counts = await readAfterSchoolPlay(dayKey, goals);
        if (day === dayKey) refreshCards.forEach(refresh => refresh());
      } catch { /* The next tap can retry storage. */ }
    });
  }

  return {
    update(active, dayKey) {
      root.hidden = !active;
      if (active) render(dayKey);
    },
  };
}
