import { configDefaults, defineConfig } from "vitest/config";

export default defineConfig({
  esbuild: { jsx: "automatic" },
  test: {
    environment: "jsdom",
    restoreMocks: true,
    exclude: [...configDefaults.exclude, "e2e/**", "tests/e2e/**"],
  },
});
