/**
 * FocusDeskBoss - Pure boss battle replay & question order (docs/CONTRACT.md C22).
 * Pure: no DOM, no storage, no network, no async. All numbers come from rules.
 */
(function (root) {
  "use strict";

  function replay(rules, battle, answers) {
    const maxHp = Math.max(0, Number(battle.hp) || 0);
    let hp = maxHp;
    let hearts = Math.max(0, Number(battle.hearts) || 0);
    const total =
      battle.total !== null && battle.total !== undefined
        ? Math.max(0, Number(battle.total) || 0)
        : Array.isArray(battle.questions)
          ? battle.questions.length
          : 0;

    const damage = Number(rules.damage);
    const critEvery = Math.max(1, Number(rules.crit_every));
    const critDamage = Number(rules.crit_damage);
    const healAmount = Number(rules.heal);
    const maxHeals = Number(rules.max_heals);
    const scoreMax = Number(rules.score_max);
    const starScores = Array.isArray(rules.star_scores) ? rules.star_scores.map(Number) : [];
    const starExp = Number(rules.star_exp);
    const starExpAbove = Number(rules.star_exp_above);
    const rematchMaxStars = Number(rules.rematch_max_stars);
    const rematchExpPercent = Number(rules.rematch_exp_percent);

    let streak = 0;
    let heals = 0;
    let shield = false;
    let wrongBefore = false;
    let down = hp === 0;
    let right = 0;
    let turn = 0;
    let result = null;

    for (const ans of answers || []) {
      if (result !== null) break;
      turn += 1;
      const used = Array.isArray(ans && ans.cards) ? ans.cards : [];
      if (used.includes("shield")) {
        shield = true;
      }

      if (ans && ans.correct) {
        right += 1;
        streak += 1;
        wrongBefore = false;
        let hit = streak % critEvery === 0 ? critDamage : damage;
        if (used.includes("double")) {
          hit *= Number(rules.double_factor);
        }
        hp = Math.max(0, hp - hit);
        if (hp === 0) {
          down = true;
        }
      } else {
        streak = 0;
        wrongBefore = true;
        if (!down) {
          if (shield) {
            shield = false;
          } else {
            hearts = Math.max(0, hearts - 1);
            if (hp < maxHp && heals < maxHeals) {
              hp = Math.min(maxHp, hp + healAmount);
              heals += 1;
            }
          }
        }
      }

      if (!down && hearts <= 0) {
        result = "lost";
      } else if (total > 0 && turn >= total) {
        result = down ? "won" : "lost";
      }
    }

    const score = total > 0 ? Math.floor((scoreMax * right) / total) : 0;

    let stars = 0;
    let bonusExp = 0;
    if (result === "won") {
      stars = 1;
      for (const threshold of starScores) {
        if (score >= threshold) stars += 1;
      }
      const attempt = Number(battle.attempt ?? 1);
      if (attempt >= 2) {
        stars = Math.min(stars, rematchMaxStars);
      }

      const kind = String(battle.kind);
      const baseExp = Number(rules[kind].win_exp);
      bonusExp = baseExp + Math.max(0, stars - starExpAbove) * starExp;
      if (attempt >= 2) {
        bonusExp = Math.floor((bonusExp * rematchExpPercent) / 100);
      }
    }

    return {
      hp,
      hearts,
      streak,
      heals,
      shield,
      wrong_before: wrongBefore,
      down,
      right,
      turn,
      result,
      score,
      stars,
      bonus_exp: bonusExp,
    };
  }

  function nextQuestion(levels, answered, wrongBefore) {
    const done = new Set(answered || []);
    const remaining = [];
    for (let i = 0; i < (levels || []).length; i++) {
      if (!done.has(i)) remaining.push(i);
    }
    if (remaining.length === 0) return null;
    if (!wrongBefore) return remaining[0];
    let best = remaining[0];
    let bestLevel = Number(levels[best]);
    for (let k = 1; k < remaining.length; k++) {
      const idx = remaining[k];
      const lvl = Number(levels[idx]);
      if (lvl > bestLevel) {
        best = idx;
        bestLevel = lvl;
      }
    }
    return best;
  }

  const FocusDeskBoss = { replay, nextQuestion };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = FocusDeskBoss;
  }
  root.FocusDeskBoss = FocusDeskBoss;
})(typeof globalThis !== "undefined" ? globalThis : window);
