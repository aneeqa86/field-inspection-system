import { defineConfig } from 'vitest/config'

export default defineConfig({
  test: {
    include: ['tests/**/*.test.ts', 'functions/tests/**/*.test.ts'],
    environment: 'node'
  }
})
