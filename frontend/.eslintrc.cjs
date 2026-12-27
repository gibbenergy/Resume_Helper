module.exports = {
  root: true,
  env: { browser: true, es2020: true },
  parser: '@typescript-eslint/parser',
  plugins: ['react-refresh'],
  extends: ['eslint:recommended', 'plugin:@typescript-eslint/recommended', 'plugin:react-hooks/recommended'],
  ignorePatterns: ['dist', 'node_modules'],
  rules: {
    // Server answers have no types yet, so "any" is used in about 80 places
    '@typescript-eslint/no-explicit-any': 'off',
    // A leading underscore marks a value that is left unused on purpose
    '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_', varsIgnorePattern: '^_' }],
    'react-refresh/only-export-components': ['warn', { allowConstantExport: true }],
  },
  overrides: [
    // These building blocks export their styles together with the component
    { files: ['src/components/ui/**'], rules: { 'react-refresh/only-export-components': 'off' } },
  ],
};
