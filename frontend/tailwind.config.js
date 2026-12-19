/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'],
      },
      colors: {
        navy: {
          50: '#EEF2F8',
          100: '#D9E1EE',
          200: '#B3C3DC',
          300: '#8199BD',
          400: '#4F6E9C',
          500: '#2F4F82',
          600: '#1F3E70',
          700: '#193B5A',
          800: '#10243A',
          900: '#10243A',
          950: '#0A1726',
        },
        teal: {
          DEFAULT: '#0D9488',
          600: '#0D9488',
          700: '#0F766E',
        },
        secondaryBlue: '#2563EB',
        alert: {
          critical: '#DC2626',
          red: '#DC2626',
          high: '#EA580C',
          orange: '#EA580C',
          medium: '#D97706',
          amber: '#D97706',
          low: '#2563EB',
          green: '#16A34A',
          completed: '#16A34A',
          pending: '#EAB308',
          inProgress: '#0D9488',
          blocked: '#991B1B',
          unavailable: '#64748B',
        },
        dept: {
          citizen: '#0D9488',
          admin: '#10243A',
          rescue: '#DC2626',
          medical: '#2563EB',
          food: '#16A34A',
          security: '#7C3AED',
        },
        surface: {
          DEFAULT: '#F4F7FA',
          card: '#FFFFFF',
          line: '#E2E8F0',
        },
        ink: {
          primary: '#172B4D',
          secondary: '#64748B',
        },
      },
      borderRadius: {
        card: '12px',
      },
      boxShadow: {
        panel: '0 1px 3px rgba(16,36,58,0.06), 0 1px 2px rgba(16,36,58,0.04)',
      },
    },
  },
  plugins: [],
};
