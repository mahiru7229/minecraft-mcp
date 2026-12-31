/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: '#0F172A',
        surface: '#1E293B',
        card: '#1B2336',
        border: '#475569',
        fg: '#F8FAFC',
        muted: '#94A3B8',
        ok: '#22C55E',
        warn: '#F59E0B',
        err: '#EF4444',
        accent: '#38BDF8',
      },
      fontFamily: {
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
        sans: ['"IBM Plex Sans"', 'system-ui', 'sans-serif'],
      },
    },
  },
  plugins: [],
};
