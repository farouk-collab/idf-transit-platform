// Application voyageur : PWA statique (SPA), servie par nginx.
export default defineNuxtConfig({
  ssr: false,
  compatibilityDate: "2024-12-01",
  devtools: { enabled: false },
  css: ["~/assets/voya.css"],
  runtimeConfig: {
    public: {
      // URLs vues par le navigateur ; surchargées au build par NUXT_PUBLIC_API_URL / NUXT_PUBLIC_ALERTS_URL.
      apiUrl: "http://127.0.0.1:8010",
      alertsUrl: "http://127.0.0.1:8020",
    },
  },
  app: {
    head: {
      htmlAttrs: { lang: "fr", "data-theme": "riviera" },
      title: "Neomeo — itinéraires et trafic en direct en Île-de-France",
      meta: [
        { name: "viewport", content: "width=device-width, initial-scale=1" },
        { name: "theme-color", content: "#ffffff" },
        { name: "description", content: "Itinéraires, prochains départs, trafic en direct et alertes sur vos lignes : travaux, grèves, manifestations, accidents." },
      ],
      link: [
        { rel: "manifest", href: "/manifest.webmanifest" },
        { rel: "icon", href: "/icon.svg", type: "image/svg+xml" },
      ],
    },
  },
});
