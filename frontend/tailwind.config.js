/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#172033",
        muted: "#6b7486",
        canvas: "#f5f7fb",
        line: "#e5e9f1",
        brand: "#1d4ed8",
      },
      boxShadow: {
        card: "0 2px 12px rgba(21, 33, 56, 0.04)",
      },
    },
  },
  plugins: [],
};
