/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        robo: {
          cherry: "#FFB7C5",
          light: "#FFE1EC",
          rose: "#C22659",
          roseDark: "#A91E4B",
          blush: "#FFF7FA",
          ink: "#201A24",
          muted: "#6E6070",
          border: "#F1DCE5",
          plum: "#281926",
        },
      },
    },
  },
  plugins: [],
};
