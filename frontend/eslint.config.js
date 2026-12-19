import js from "@eslint/js"
import reactHooks from "eslint-plugin-react-hooks"
import globals from "globals"
import tseslint from "typescript-eslint"

// Application code is linted; vendored shadcn/ReUI registry components and their examples are left as installed.
export default tseslint.config(
  { ignores: ["node_modules", "src/components/ui/**", "src/components/reui/**", "src/components/examples/**", "../dashboard/web/react/**", "dist/**"] },
  { files: ["src/**/*.{ts,tsx}"], extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: { globals: { ...globals.browser } },
    plugins: { "react-hooks": reactHooks },
    rules: { ...reactHooks.configs.recommended.rules, "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_", varsIgnorePattern: "^_" }], "react-hooks/set-state-in-effect": "off", "react-hooks/purity": "off", "react-hooks/immutability": "off", "react-hooks/refs": "off" } },
)
