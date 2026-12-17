// Hermetic offline Google Fonts responses for Next.js webpack build/test runs (test config only).
module.exports = {
  'https://fonts.googleapis.com/css2?family=Noto+Sans:wght@400;500&display=swap': `
@font-face {
  font-family: 'Noto Sans';
  font-style: normal;
  font-weight: 400;
  font-display: swap;
  src: url(https://fonts.gstatic.com/s/notosans/v1/mock-400.woff2) format('woff2');
}
@font-face {
  font-family: 'Noto Sans';
  font-style: normal;
  font-weight: 500;
  font-display: swap;
  src: url(https://fonts.gstatic.com/s/notosans/v1/mock-500.woff2) format('woff2');
}
`,
  'https://fonts.googleapis.com/css2?family=Noto+Sans+Display:wght@600;700&display=swap': `
@font-face {
  font-family: 'Noto Sans Display';
  font-style: normal;
  font-weight: 600;
  font-display: swap;
  src: url(https://fonts.gstatic.com/s/notosansdisplay/v1/mock-600.woff2) format('woff2');
}
@font-face {
  font-family: 'Noto Sans Display';
  font-style: normal;
  font-weight: 700;
  font-display: swap;
  src: url(https://fonts.gstatic.com/s/notosansdisplay/v1/mock-700.woff2) format('woff2');
}
`,
};
