import type { Config } from 'tailwindcss';

const config: Config = {
  content: [
    './src/app/**/*.{ts,tsx}',
    './src/components/**/*.{ts,tsx}',
  ],
  theme: {
    extend: {
      colors: {
        bg: {
          DEFAULT: '#0A0A0A',
          raised: '#141414',
          elevated: '#1C1C1C',
        },
        accent: {
          DEFAULT: '#FF6B35',
          secondary: '#4FC3F7',
        },
        text: {
          DEFAULT: '#F5F5F5',
          muted: '#A1A1A1',
          dim: '#6B6B6B',
        },
        border: {
          DEFAULT: '#2A2A2A',
        },
      },
      fontFamily: {
        display: ['Syne', 'sans-serif'],
        sans: ['"DM Sans"', 'system-ui', 'sans-serif'],
      },
      fontSize: {
        'kpi': ['3.5rem', { lineHeight: '1', fontWeight: '700' }],
      },
    },
  },
  plugins: [],
};

export default config;
