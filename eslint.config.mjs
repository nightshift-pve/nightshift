// Only rules that find mistakes; the page itself is written compactly on purpose
const browser = Object.fromEntries(['window', 'document', 'navigator', 'location', 'history', 'sessionStorage', 'localStorage', 'fetch', 'setTimeout', 'clearTimeout',
  'setInterval', 'clearInterval', 'requestAnimationFrame', 'cancelAnimationFrame', 'addEventListener', 'matchMedia', 'getSelection', 'performance', 'structuredClone', 'URL', 'URLSearchParams', 'Blob', 'File', 'FileReader',
  'FormData', 'Event', 'Element', 'HTMLElement', 'Node', 'ResizeObserver', 'IntersectionObserver', 'MutationObserver', 'CSS', 'crypto', 'TextDecoder', 'TextEncoder', 'btoa', 'atob',
  'innerWidth', 'innerHeight', 'scrollY', 'scrollTo', 'getComputedStyle', 'console', 'AbortController', 'XMLHttpRequest', 'queueMicrotask'].map(x => [x, 'readonly']));

const rules = Object.fromEntries(['no-undef', 'no-unused-vars', 'no-dupe-keys', 'no-dupe-args', 'no-dupe-else-if', 'no-duplicate-case', 'no-unreachable', 'no-const-assign', 'no-self-assign', 'no-self-compare',
    'valid-typeof', 'use-isnan', 'no-func-assign', 'no-loss-of-precision', 'no-obj-calls', 'no-sparse-arrays', 'no-unsafe-negation', 'no-unsafe-finally', 'no-eval', 'no-implied-eval', 'no-new-func',
    'no-redeclare', 'no-invalid-regexp', 'no-empty-character-class', 'no-async-promise-executor', 'no-unsafe-optional-chaining', 'getter-return', 'no-setter-return', 'no-this-before-super', 'no-class-assign']
    .map(rule => [rule, 'error']));

export default [
  { files: ['src/web/*.js'], languageOptions: { ecmaVersion: 2024, sourceType: 'script', globals: browser }, rules },
  { files: ['site/business-demo/*.js'], languageOptions: { ecmaVersion: 2024, sourceType: 'module', globals: browser }, rules },
];
