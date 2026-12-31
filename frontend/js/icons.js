/*!
 * FocusDeckIcons - drawn for FocusDesk in the line of the bottom menu. Names are kept from the former set.
 */
(function (root) {
  "use strict";

  const ICONS = {
    "book": '<path class="m" d="M32 17Q22 9 7 12Q6 31 8 49Q22 46 32 54Q42 46 56 49Q58 31 57 12Q42 9 32 17Z"/><path d="M32 17Q33 36 32 54"/>',
    "code": '<path d="M22 18Q13 25 7 32Q14 40 23 47"/><path d="M42 17Q51 25 57 32Q51 40 41 46"/><path d="M37 11Q31 32 27 53"/>',
    "calculator": '<path class="m" d="M14 8Q32 5 50 8Q53 32 50 56Q32 59 14 56Q11 32 14 8Z"/><path d="M23 19Q32 17 41 19L41 26Q32 28 23 26Z"/><path class="d" d="M23 38v.1M32 38v.1M41 38v.1M23 48v.1M32 48v.1M41 48v.1"/>',
    "languages": '<path d="M7 15Q22 13 37 15M22 7V14M31 15Q26 31 9 40M14 23Q21 35 34 40"/><path d="M31 57Q37 42 43 28Q50 42 56 57M35 47Q43 46 51 47"/>',
    "zap": '<path class="m" d="M37 5Q24 20 12 36Q20 37 29 36Q28 47 25 59Q39 43 52 26Q43 26 34 27Q36 16 37 5Z"/>',
    "cpu": '<path class="m" d="M32 13Q25 5 17 12Q8 14 10 24Q4 32 11 40Q12 51 22 51Q28 57 32 50Q36 57 42 51Q53 50 53 40Q60 32 54 24Q56 13 47 12Q39 5 32 13Z"/><path d="M32 13Q33 32 32 50M21 27Q25 25 26 30M43 27Q39 25 38 30"/>',
    "library": '<path class="m" d="M8 12Q13 10 19 12L19 54Q13 56 8 54Z"/><path class="m" d="M19 20Q25 18 31 20L31 54Q25 56 19 54Z"/><path class="m" d="M36 17L47 13L58 51L47 55Z"/>',
    "target": '<path class="m" d="M32 6Q55 7 58 31Q58 55 33 58Q8 57 6 33Q7 8 32 6Z"/><path d="M32 19Q44 20 45 32Q44 44 32 45Q20 44 19 32Q20 20 32 19Z"/><path class="d" d="M32 32v.1"/>',
    "flame": '<g transform="translate(3.6 .4) scale(.875)" stroke="none"><path fill="#ff7d26" d="M33 4C36 18 54 24 54 45C54 59 44 68 32 68C19 68 10 59 10 47C10 39 15 33 20 29C21 35 24 37 27 37C25 25 28 13 33 4Z"/><path fill="#ffd666" d="M32 31C35 40 46 43 46 53C46 61 39 65 32 65C24 65 18 61 18 54C18 48 24 45 25 41C28 44 30 43 32 31Z"/></g>',
    "moon": '<path class="m" d="M39 7Q21 8 13 24Q8 42 23 54Q42 62 56 44Q39 47 31 35Q25 21 39 7Z"/>',
    "smile": '<path class="m" d="M32 6Q55 7 58 31Q58 55 33 58Q8 57 6 33Q7 8 32 6Z"/><path d="M23 24v5M41 24v5"/><path d="M20 38Q32 50 44 38"/>',
    "settings": '<path class="m" d="M26.5 14.3L26.8 6.5L37.2 6.5L37.5 14.3L42.4 16.7L48.7 12.1L55.1 20.2L49.2 25.3L50.4 30.6L58.0 32.6L55.7 42.7L48.0 41.3L44.6 45.6L47.7 52.7L38.4 57.2L34.7 50.3L29.3 50.3L25.6 57.2L16.3 52.7L19.4 45.6L16.0 41.3L8.3 42.7L6.0 32.6L13.6 30.6L14.8 25.3L8.9 20.2L15.3 12.1L21.6 16.7Z"/><path d="M32 24Q40 25 40 32Q40 40 32 40Q24 40 24 32Q24 25 32 24Z"/>',
    "lock": '<path class="m" d="M12 30Q32 27 52 30Q54 43 51 56Q32 59 13 56Q10 43 12 30Z"/><path d="M20 28Q18 8 32 7Q46 8 44 28"/><path d="M32 40V47"/>',
    "eye": '<path class="m" d="M5 33Q18 14 33 14Q48 14 59 32Q47 50 32 50Q17 50 5 33Z"/><path d="M32 24Q40 25 40 32Q40 40 32 40Q24 40 24 32Q24 25 32 24Z"/>',
    "eye-off": '<path d="M6 27Q32 53 58 27"/><path d="M15 37Q12 42 8 46M26 43Q25 49 23 54M39 43Q40 49 42 54M50 36Q53 41 57 45"/>',
    "info": '<path class="m" d="M32 6Q55 7 58 31Q58 55 33 58Q8 57 6 33Q7 8 32 6Z"/><path class="d" d="M32 21v.1"/><path d="M32 30v15"/>',
    "alert-triangle": '<path class="m" d="M32 7Q35 7 37 11Q48 30 57 50Q59 56 52 57Q32 59 12 57Q5 56 7 50Q16 30 27 11Q29 7 32 7Z"/><path d="M32 23V37"/><path class="d" d="M32 47v.1"/>',
    "file": '<path class="m" d="M15 7Q28 5 40 7L51 18Q53 38 50 57Q32 59 14 57Q11 32 15 7Z"/><path d="M39 8Q38 15 40 19L50 19"/>',
    "file-text": '<path class="m" d="M15 7Q28 5 40 7L51 18Q53 38 50 57Q32 59 14 57Q11 32 15 7Z"/><path d="M39 8Q38 15 40 19L50 19"/><path d="M23 32Q31 31 41 32M23 43Q29 42 36 43"/>',
    "file-code": '<path class="m" d="M15 7Q28 5 40 7L51 18Q53 38 50 57Q32 59 14 57Q11 32 15 7Z"/><path d="M39 8Q38 15 40 19L50 19"/><path d="M27 30Q23 34 20 38Q23 42 27 46M37 30Q41 34 44 38Q41 42 37 46"/>',
    "layers": '<path class="m" d="M32 8Q45 14 57 21Q45 29 32 34Q19 29 7 21Q19 14 32 8Z"/><path d="M8 33Q20 41 32 46Q44 41 56 33"/><path d="M8 45Q20 53 32 58Q44 53 56 45"/>',
    "smartphone": '<path class="m" d="M19 6Q32 4 45 6Q48 32 45 58Q32 60 19 58Q16 32 19 6Z"/><path d="M28 49H36"/>',
    "laptop": '<path class="m" d="M13 13Q32 10 51 13Q53 27 51 42Q32 44 13 42Q11 27 13 13Z"/><path d="M6 52Q32 57 58 52"/>',
    "wifi-off": '<path d="M6 25Q14 16 25 13M39 13Q50 16 58 25M16 37Q19 34 24 32M45 34Q47 35 48 37"/><path class="d" d="M32 50v.1"/><path d="M11 7Q32 32 53 57"/>',
    "clock": '<path class="m" d="M32 6Q55 7 58 31Q58 55 33 58Q8 57 6 33Q7 8 32 6Z"/><path d="M32 18Q33 26 32 33Q37 36 43 38"/>',
    "refresh-cw": '<path d="M10 27Q15 10 32 9Q46 9 53 22M54 37Q49 54 32 55Q18 55 11 42"/><path d="M55 9Q54 16 54 23Q47 24 40 23M9 55Q10 48 10 41Q17 40 24 41"/>',
    "rotate-ccw": '<path d="M11 26Q18 10 33 9Q54 11 55 32Q53 54 32 55Q17 54 11 42"/><path d="M9 10Q10 18 10 27Q18 28 26 27"/>',
    "sparkles": '<path class="m" d="M27 9Q30 28 48 33Q30 37 27 56Q24 37 6 33Q24 28 27 9Z"/><path d="M50 7V20M43.500 13.500H56.500"/>',
    "check": '<path d="M9 34Q17 41 24 50Q37 26 56 13"/>',
    "check-circle": '<path class="m" d="M32 6Q55 7 58 31Q58 55 33 58Q8 57 6 33Q7 8 32 6Z"/><path d="M19 33Q25 37 29 43Q35 30 46 22"/>',
    "x-circle": '<path class="m" d="M32 6Q55 7 58 31Q58 55 33 58Q8 57 6 33Q7 8 32 6Z"/><path d="M23 23Q33 32 41 41M41 23Q32 32 23 41"/>',
    "help-circle": '<path class="m" d="M32 6Q55 7 58 31Q58 55 33 58Q8 57 6 33Q7 8 32 6Z"/><path d="M24 25Q25 17 33 17Q42 18 41 26Q40 32 32 34V38"/><path class="d" d="M32 47v.1"/>',
    "upload": '<path d="M32 42V9M19 22Q26 16 32 9Q38 16 45 22"/><path d="M9 41Q8 49 10 56Q32 59 54 56Q56 49 55 41"/>',
    "download": '<path d="M32 8V41M19 29Q26 35 32 42Q38 35 45 29"/><path d="M9 41Q8 49 10 56Q32 59 54 56Q56 49 55 41"/>',
    "route": '<path class="m" d="M13 43Q21 44 21 51Q20 58 13 58Q6 57 6 50Q6 44 13 43ZM51 6Q58 7 58 14Q57 21 50 21Q43 20 43 13Q44 6 51 6Z"/><path d="M21 51H42Q54 50 53 41Q52 32 41 32H23Q11 31 12 22Q13 14 24 14H43"/>',
    "gift": '<path class="m" d="M8 22Q32 19 56 22L55 34Q32 36 9 34Z"/><path class="m" d="M13 35L15 56Q32 59 49 56L51 35"/><path d="M32 21V57"/><path d="M32 21Q20 21 18 13Q20 5 27 10Q31 14 32 21Q33 14 37 10Q44 5 46 13Q44 21 32 21Z"/>',
    "star": '<path class="m" d="M32 6Q35 15 40 23Q49 23 58 26Q52 33 45 40Q47 49 48 58Q40 54 32 49Q24 54 16 58Q17 49 19 40Q12 33 6 26Q15 23 24 23Q29 15 32 6Z"/>',
    "play": '<path class="m" d="M18 9Q37 19 53 32Q37 46 18 55Q14 32 18 9Z"/>',
    "trophy": '<path class="m" d="M18 9Q32 7 46 9Q48 37 32 39Q16 37 18 9Z"/><path d="M18 14H8Q7 28 20 29M46 14H56Q57 28 44 29"/><path d="M32 39V49M20 56Q32 51 44 56"/>',
    "bookmark": '<path class="m" d="M16 8Q32 5 48 8Q50 32 48 56Q40 50 32 45Q24 50 16 56Q14 32 16 8Z"/>',
    "pencil": '<path class="m" d="M9 55Q11 47 14 39Q28 24 42 10Q48 7 54 13Q58 19 54 24Q40 37 25 51Q17 53 9 55Z"/><path d="M36 17Q42 22 48 29"/>',
    "search": '<path class="m" d="M27 7Q46 8 47 27Q46 46 27 47Q8 46 7 27Q8 8 27 7Z"/><path class="t" d="M42 42Q49 48 56 56"/>',
    "chevron-right": '<path d="M24 12Q34 22 42 32Q34 42 24 52"/>',
    "chevron-down": '<path d="M12 24Q22 34 32 42Q42 34 52 24"/>',
    "arrow-up": '<path d="M32 56V10M15 27Q24 19 32 10Q40 19 49 27"/>',
    "plus": '<path d="M32 9Q33 32 32 55M9 32Q32 31 55 32"/>',
    "x": '<path d="M13 13Q32 33 51 51M51 13Q32 32 13 51"/>',
    "flag": '<path d="M14 7Q15 32 13 58"/><path class="m" d="M14 11Q24 5 34 11Q43 17 54 11Q52 24 54 36Q44 42 34 36Q24 30 14 36"/>',
    "swords": '<path d="M56 8L45 10L36 20M56 8L54 19L45 28M14 33L31 50M20 44L8 56"/><path class="m" d="M8 8L19 10L43 37L37 43L10 19Z"/><path d="M33 50L50 33M44 44L56 56"/>',
    "message-circle": '<path class="m" d="M8 14Q32 6 56 13Q60 30 55 44Q42 49 28 47L15 57L17 45Q9 44 8 40Q4 27 8 14Z"/>',
    "dumbbell": '<path class="m" d="M9 18Q14 15 19 18L20 27Q32 25 44 27L45 18Q50 15 55 18Q57 32 55 46Q50 49 45 46L44 37Q32 39 20 37L19 46Q14 49 9 46Q7 32 9 18Z"/>',
    "lightbulb": '<path class="m" d="M32 6Q51 7 52 24Q51 34 42 41L41 48H23L22 41Q13 34 12 24Q13 7 32 6Z"/><path d="M25 58H39"/>',
    "key": '<path class="m" d="M20 26Q33 27 33 40Q32 53 19 54Q7 53 6 40Q7 27 20 26Z"/><path d="M29 31Q42 19 55 8M44 18Q48 22 52 27M36 25Q39 28 42 32"/>',
    "trash": '<path d="M8 17Q32 13 56 17M23 14Q24 6 32 6Q40 6 41 14"/><path class="m" d="M14 18L17 56Q32 59 47 56L50 18"/><path d="M27 30L28 45M38 30L37 45"/>',
    "save": '<path class="m" d="M10 9Q28 7 44 9L55 20Q57 38 54 55Q32 58 10 55Q7 32 10 9Z"/><path d="M20 9V21Q31 22 41 21V9M18 56V39Q32 37 46 39V56"/>',
    "user": '<path class="m" d="M32 6C44 5 47 16 45 23C43 32 38 35 32 35C24 35 19 29 19 20C19 11 25 6 32 6ZM9 58C10 45 19 40 32 40C46 40 55 46 55 58Q32 61 9 58Z"/>',
    "log-out": '<path class="m" d="M36 8Q24 6 12 8Q9 32 12 56Q24 58 36 56"/><path d="M27 32H56M45 20Q51 26 57 32Q51 38 45 44"/>',
    "calendar": '<path class="m" d="M9 14Q32 11 55 14Q57 36 54 56Q32 59 10 56Q7 36 9 14Z"/><path d="M8 28Q32 26 56 28M21 7V18M43 7V18"/>',
    "flip": '<path d="M9 26Q14 11 32 10Q46 10 53 20M55 38Q50 53 32 54Q18 54 11 44"/><path d="M55 8Q54 14 54 21Q47 22 41 21M9 56Q10 50 10 43Q17 42 23 43"/>',
    "chart": '<path d="M8 8Q9 32 8 56Q32 57 57 56"/><path d="M20 46V34M32 46V20M44 46V28"/>',
  };

  const SUBJECT_EMOJI_MAP = {
    "📘": "book",
    "💻": "code",
    "🧮": "calculator",
    "🇯🇵": "languages",
    "⚡": "zap",
    "🧠": "cpu",
    "📚": "library",
    "🎯": "target",
  };

  function svg(name, opts) {
    const key = Object.prototype.hasOwnProperty.call(ICONS, name) ? name : "book";
    const body = ICONS[key];
    const extraClass = opts && opts.className ? " " + String(opts.className).replace(/[^a-zA-Z0-9 _-]/g, "") : "";
    const size = opts && Number(opts.size) > 0 ? Number(opts.size) : null;
    const sizeAttr = size ? ` width="${size}" height="${size}" style="width:${size}px;height:${size}px;"` : "";
    return `<svg class="lucide-icon${extraClass}" data-icon="${key}" aria-hidden="true" viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="5.8" stroke-linecap="round" stroke-linejoin="round"${sizeAttr}>${body}</svg>`;
  }

  function fromSubjectEmoji(emoji) {
    const key = String(emoji || "").trim();
    return Object.prototype.hasOwnProperty.call(SUBJECT_EMOJI_MAP, key)
      ? SUBJECT_EMOJI_MAP[key]
      : "book";
  }

  function subjectSvg(emoji, opts) {
    return svg(fromSubjectEmoji(emoji), opts);
  }

  root.FocusDeckIcons = {
    svg: svg,
    fromSubjectEmoji: fromSubjectEmoji,
    subjectSvg: subjectSvg,
  };
})(typeof globalThis !== "undefined" ? globalThis : window);
