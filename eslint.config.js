import js from '@eslint/js'
import tseslint from 'typescript-eslint'
import globals from 'globals'

export default tseslint.config(
  {
    ignores: ['node_modules/**', '**/node_modules/**', 'dist/**', '**/dist/**', 'coverage/**', '.pnpm-store/**', '.venv/**', '**/build/**', '.vercel/**']
  },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ['**/*.{js,mjs,ts}'],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: 'module',
      globals: { ...globals.node }
    },
    rules: {
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
      'no-console': 'off'
    }
  },
  {
    // Status page scripts run in the browser (served as static files by Vercel from functions/web/).
    files: ['functions/web/**/*.js'],
    languageOptions: { globals: { ...globals.browser } }
  },
  {
    // Survey123 custom JavaScript: plain functions in a script file, no modules, no DOM, no network.
    // The same file is loaded by the form (pulldata("@javascript", ...)) and by the unit tests.
    files: ['surveys/*/scripts/*.js', 'functions/src/scoring/*.cjs'],
    languageOptions: { ecmaVersion: 5, sourceType: 'script', globals: { module: 'readonly' } },
    rules: { 'no-unused-vars': 'off', '@typescript-eslint/no-unused-vars': 'off', 'no-var': 'off' }
  }
)
