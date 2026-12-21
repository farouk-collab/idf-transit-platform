<template>
  <span class="logo">
    <svg viewBox="0 0 32 32" width="30" height="30" aria-hidden="true">
      <defs>
        <linearGradient id="nm" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stop-color="var(--primary)" />
          <stop offset="1" stop-color="var(--accent)" />
        </linearGradient>
      </defs>
      <path d="M4 29V3h6.5l11 16.5V3H28v26h-6.5l-11-16.5V29z" fill="url(#nm)" />
      <circle cx="25" cy="5" r="3" fill="var(--accent)" />
    </svg>
    <span>Neomeo</span>
  </span>
</template>

<style scoped>
.logo { display: inline-flex; align-items: center; gap: 10px; font-size: 26px; font-weight: 800; letter-spacing: -0.03em; color: var(--text); }
</style>
