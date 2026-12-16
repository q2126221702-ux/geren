/**
 * 全站共享元数据：题库分类、版本号等。
 * 供 app.js、wrong-book.js 及测试脚本对齐使用。
 *
 * 分类规则（向后兼容）：
 *   1. manifest 里的题库条目写了 "category": "xxx" → 用该分类；
 *   2. 否则沿用老规则：id 在 INDUSTRIAL_QUIZ_IDS 里算 industrial，其余算 english。
 *   3. 首页显示哪些分类由 manifest 决定 —— 有题库的分类才会出现，
 *      名字/副标题可用 manifest.categories 覆盖（见 getCategories）。
 */
(function () {
  'use strict';

  const INDUSTRIAL_QUIZ_IDS = new Set([
    'profinet',
    'opc',
    'modbus',
    'serial',
    'comprehensive',
    'exam100',
  ]);

  // 内置分类：manifest 未声明时使用；manifest.categories 里的同 id 项会覆盖 name/hint
  const DEFAULT_CATEGORIES = [
    {
      id: 'industrial',
      name: '工业以太网',
      hint: 'Profinet · OPC · MODBUS · 综合考核',
      badge: '工业',
      accent: 'blue',
    },
    {
      id: 'english',
      name: '英语',
      hint: '翻译 · 语法 · iWords · 单词速记',
      badge: '英语',
      accent: 'violet',
    },
  ];

  const ACCENTS = ['blue', 'violet', 'emerald', 'amber', 'rose', 'sky', 'teal', 'slate'];

  /** 支持传 id 字符串或 manifest 条目对象 */
  function categoryOf(target) {
    if (target && typeof target === 'object') {
      const declared = String(target.category || '').trim();
      if (declared) return declared;
      return INDUSTRIAL_QUIZ_IDS.has(target.id) ? 'industrial' : 'english';
    }
    return INDUSTRIAL_QUIZ_IDS.has(String(target || '')) ? 'industrial' : 'english';
  }

  function getQuizCategory(target) {
    return categoryOf(target);
  }

  /**
   * 返回当前 manifest 实际用到的分类（按出现顺序，默认两类优先）。
   * 每项：{ id, name, hint, badge, accent }
   */
  function getCategories(manifest) {
    const quizzes = Array.isArray(manifest?.quizzes) ? manifest.quizzes : [];
    const declared = Array.isArray(manifest?.categories) ? manifest.categories : [];
    const byId = new Map();

    DEFAULT_CATEGORIES.forEach((c) => byId.set(c.id, { ...c }));
    declared.forEach((c) => {
      const id = String(c?.id || '').trim();
      if (!id) return;
      const base = byId.get(id) || {
        id,
        name: id,
        hint: '',
        badge: id.slice(0, 4),
        accent: ACCENTS[byId.size % ACCENTS.length],
      };
      byId.set(id, { ...base, ...c, id, name: String(c?.name || base.name) });
    });
    quizzes.forEach((q) => {
      const id = categoryOf(q);
      if (!byId.has(id)) {
        byId.set(id, {
          id,
          name: id,
          hint: '',
          badge: id.slice(0, 4),
          accent: ACCENTS[byId.size % ACCENTS.length],
        });
      }
    });

    const used = new Set(quizzes.map(categoryOf));
    const list = [...byId.values()].filter((c) => used.has(c.id));
    if (list.length) return list;
    return [...byId.values()].slice(0, 1);
  }

  function categoryMeta(manifest, categoryId) {
    const cats = getCategories(manifest);
    return cats.find((c) => c.id === categoryId) || cats[0] || DEFAULT_CATEGORIES[0];
  }

  function categoryName(manifest, categoryId) {
    return categoryMeta(manifest, categoryId).name;
  }

  window.QuizMeta = {
    INDUSTRIAL_QUIZ_IDS,
    DEFAULT_CATEGORIES,
    getQuizCategory,
    categoryOf,
    getCategories,
    categoryMeta,
    categoryName,
  };
})();
