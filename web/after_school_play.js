import { advanceAfterSchoolPlay, readAfterSchoolPlay } from "./routine_store.js?release=v43";

// 한글나라 학습 어휘. 동그라미가 표시된 호의 단원을 복습에 우선한다.
const REVIEW_LESSONS = [
  ["🍉 수박", "🍇 포도", "🍌 바나나", "🍎 사과"], // 02 과일
  ["👖 바지", "@skirt 치마", "🧦 양말", "🧢 모자"], // 03 옷
  ["💧 물", "🥛 우유", "🧃 주스", "🍞 빵", "🍬 사탕", "🍦 아이스크림"], // 04 간식
  ["🧻 휴지", "@towel 수건", "🧼 비누", "☕ 컵", "@toothpaste 치약", "🪥 칫솔"], // 05 세면 도구
  ["🐶 강아지", "🐱 고양이", "🐤 병아리", "🦆 오리", "🐄 소", "🐖 돼지"], // 08 동물1
  ["🌳 나무", "🐦 새", "🌸 꽃", "🐝 벌", "🕷️ 거미", "🦋 나비"], // 09 자연
  ["📕 책", "☂️ 우산", "🎒 가방", "👞 구두", "🧸 인형", "🪑 의자"], // 10 물건1
  ["🚲 자전거", "🏍️ 오토바이", "🚌 버스", "🚆 기차", "✈️ 비행기", "🚢 배"], // 11 탈것
];
const UPCOMING_LESSONS = [
  ["🐻 곰", "🦛 하마", "🐯 호랑이", "🦁 사자", "🦒 기린", "🐘 코끼리"], // 14 동물2
  ["🖍️ 크레파스", "🎺 나팔", "🥁 북", "⚽ 공", "✂️ 가위", "🎈 풍선"], // 15 물건2
  ["🍠 고구마", "🍅 토마토", "🥒 오이", "🌽 옥수수", "🧅 양파", "🥕 당근"], // 16 채소
  ["🐸 개구리", "🐒 원숭이", "🦓 얼룩말", "@ostrich 타조", "🐢 거북", "🐊 악어"], // 17 동물3
  ["@fridge 냉장고", "🎹 피아노", "🕰️ 시계", "@iron 다리미", "📷 카메라", "☎️ 전화기"], // 20 물건3
  ["🦏 코뿔소", "🦌 사슴", "🐑 양", "🐇 토끼", "🐍 뱀", "🐿️ 다람쥐"], // 21 동물4
];
const PICTURE_TILES = ["@skirt", "@towel", "@toothpaste", "@fridge", "@iron", "@ostrich"];

const SMALL = [1, 2, 3, 4, 5];
const LARGE = [6, 7, 8, 9, 10];
const COUNT_SHAPES = [
  ["circle", "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Z"],
  ["triangle", "M12 3 22 21H2Z"],
  ["square", "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z"],
  ["star", "m12 2 3 6.4 7 1-5 5 1.1 7L12 18l-6.1 3.4 1.1-7-5-5 7-1Z"],
  ["heart", "M12 21C8 18.5 2.5 14.3 2.5 9.3a5.1 5.1 0 0 1 9.5-2.5 5.1 5.1 0 0 1 9.5 2.5c0 5-5.5 9.2-9.5 11.7Z"],
  ["diamond", "m12 2 10 10-10 10L2 12Z"],
];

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

function dailyWords(day) {
  const cycle = Math.floor(day / 3);
  const review = day - cycle * 3 < 2;
  const lessons = review ? REVIEW_LESSONS : UPCOMING_LESSONS;
  const lessonDay = review ? day - cycle : cycle;
  const lesson = dailyItem(lessons, lessonDay, 63);
  // Each lesson appears once per round. Advance by four within six-word lessons.
  const start = Math.floor(lessonDay / lessons.length) * 4;
  return Array.from({ length: 4 }, (_, index) => lesson[(start + index) % lesson.length]);
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  if (text) node.textContent = text;
  return node;
}

function wordPicture(token) {
  const tile = PICTURE_TILES.indexOf(token);
  const picture = element("span", "play-picture", tile < 0 ? token : "");
  picture.setAttribute("aria-hidden", "true");
  if (tile >= 0) {
    const art = element("span", "play-picture-art");
    art.style.backgroundPosition = `${tile % 3 * 50}% ${Math.floor(tile / 3) * 100}%`;
    picture.append(art);
  }
  return picture;
}

function countMark(outline) {
  const ns = "http://www.w3.org/2000/svg";
  const mark = document.createElementNS(ns, "svg");
  mark.setAttribute("class", "play-dot");
  mark.setAttribute("viewBox", "0 0 24 24");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", outline);
  mark.append(path);
  return mark;
}

export function createAfterSchoolPlay(root, {
  attachHoldBehavior, playSound, prepareWords,
  readPlay = readAfterSchoolPlay, advancePlay = advanceAfterSchoolPlay,
}) {
  let day;
  let pending = Promise.resolve();

  function announce(text) {
    root.querySelector("[role=status]").textContent = text;
  }

  function animate(node, className) {
    node.classList.remove(className);
    // Restart the short touch feedback even when taps arrive close together.
    void node.getBoundingClientRect();
    node.classList.add(className);
  }

  function render(dayKey) {
    if (day === dayKey) return;
    day = dayKey;
    prepareWords();
    const dayNumber = Math.floor(Date.parse(dayKey + "T00:00:00Z") / 86_400_000);
    const goals = [dailyItem(SMALL, dayNumber, 13), dailyItem(LARGE, dayNumber, 83)];
    const words = dailyWords(dayNumber);
    const [shape, outline] = dailyItem(COUNT_SHAPES, dayNumber, 47);
    let counts = [0, 0];
    const counters = element("div", "play-counters");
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
      dots.setAttribute("aria-hidden", "true");
      dots.dataset.shape = shape;
      dots.style.setProperty("--play-dot-columns", Math.min(5, goal));
      const filledDots = Array.from({ length: goal }, () => countMark(outline));
      dots.append(...filledDots);
      const error = element("span", "play-save-error", "다시 눌러요");
      error.hidden = true;
      card.append(numeral, dots, error);
      counters.append(card);

      function refresh() {
        const count = counts[index];
        const complete = count === goal;
        card.dataset.count = String(count);
        card.toggleAttribute("data-complete", complete);
        error.hidden = true;
        filledDots.forEach((dot, position) => dot.toggleAttribute("data-filled", position < count));
        card.setAttribute("aria-label", (complete ? goal + "개 세기 완료"
          : goal + "개 세기, " + count + "개 채움") + ", 1초간 눌러 초기화");
      }

      function applyCount(reset) {
        pending = pending.then(async () => {
          if (day !== dayKey) return;
          let result;
          try {
            result = await advancePlay(dayKey, goals, index, reset);
          } catch {
            if (day !== dayKey || root.hidden) return;
            error.hidden = false;
            announce("저장하지 못했어요. 다시 눌러요.");
            return;
          }
          if (day !== dayKey) return;
          counts = result.counts;
          const count = counts[index];
          card.classList.remove("play-celebrate");
          refreshCards.forEach(refreshCard => refreshCard());
          if (root.hidden || !result.changed) return;
          if (count === 0) {
            animate(card, "play-touch");
            announce(goal + "개 카드 초기화");
            playSound("reset");
          } else {
            animate(filledDots[count - 1], "play-touch");
            if (count === goal) animate(card, "play-celebrate");
            announce(count === goal ? goal + "개 다 셌어요!" : count + "개");
            playSound(count === goal ? "win" : "count", count);
          }
        });
      }
      attachHoldBehavior(card, 1000, ratio => card.style.setProperty("--play-hold", ratio),
        () => applyCount(true), () => applyCount(false));

      return refresh;
    });

    for (const entry of words) {
      const split = entry.indexOf(" ");
      const word = entry.slice(split + 1);
      const button = element("button", "play-word");
      button.type = "button";
      const picture = wordPicture(entry.slice(0, split));
      const name = element("span", "play-word-name", word);
      const sparkle = element("span", "play-sparkle", "✦");
      sparkle.setAttribute("aria-hidden", "true");
      button.append(picture, name, sparkle);
      button.addEventListener("click", () => {
        touchedWord?.classList.remove("play-word-touched");
        touchedWord = button;
        animate(button, "play-word-touched");
        playSound("word", word);
      });
      wordList.append(button);
    }
    root.replaceChildren(counters, wordList, status);
    refreshCards.forEach(refresh => refresh());
    pending = pending.then(async () => {
      if (day !== dayKey) return;
      try {
        counts = await readPlay(dayKey, goals);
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
