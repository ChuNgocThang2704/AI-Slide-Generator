export const TEMPLATES = [
  {
    id: 'auto-topic',
    name: 'Tự động theo chủ đề',
    colors: { primary: '#a78bfa' },
    preview: 'linear-gradient(135deg,#071a3d 0%,#4338ca 48%,#db2777 100%)',
    isLight: false,
    isDynamic: true,
  },
  {
    id: 'gen-topic',
    name: 'Template theo prompt',
    colors: { primary: '#ff6584' },
    preview: 'linear-gradient(135deg,#ff6584 0%,#f9b34a 35%,#3ddc97 65%,#6c63ff 100%)',
    isLight: false,
    isGenerative: true,
  },
  { id: 'soft-blue', name: 'Soft Blue', colors: { primary: '#0f4c81' }, preview: '#ffffff', isLight: true, isDefault: true },
  { id: 'royal-purple', name: 'Royal Purple', colors: { primary: '#9948FF' }, preview: 'linear-gradient(135deg,#0b0518,#1a0f30)', isLight: false },
  { id: 'clean-white', name: 'Clean White', colors: { primary: '#4f46e5' }, preview: '#ffffff', isLight: true },
  { id: 'modern-dark', name: 'Modern Dark', colors: { primary: '#6c63ff' }, preview: 'linear-gradient(135deg,#0d0d1a,#1c1c3a)', isLight: false },
  { id: 'playful-yellow', name: 'Playful Yellow', colors: { primary: '#f59e0b' }, preview: 'linear-gradient(135deg,#fffbeb,#fef9e7)', isLight: true },
  { id: 'gradient-border', name: 'Gradient Border', colors: { primary: '#6c63ff' }, preview: '#f8fafc', isLight: true },
  { id: 'blue-planet', name: 'Blue Planet', colors: { primary: '#00f2fe' }, preview: 'linear-gradient(145deg,#02001a,#04022a,#0b0754)', isLight: false },
  { id: 'nature-green', name: 'Nature Green', colors: { primary: '#27ae60' }, preview: 'linear-gradient(135deg,#0a2318,#0f3426)', isLight: false },
  { id: 'tech-purple', name: 'Tech Purple', colors: { primary: '#e056fd' }, preview: 'linear-gradient(135deg,#0a0015,#160026)', isLight: false },
  { id: 'ocean-teal', name: 'Ocean Teal', colors: { primary: '#14b8a6' }, preview: 'linear-gradient(135deg,#ecfeff,#ccfbf1)', isLight: true },
  { id: 'editorial-paper', name: 'Editorial Paper', colors: { primary: '#c2410c' }, preview: 'linear-gradient(135deg,#f9f2e6,#efe4d0)', isLight: true },
  { id: 'midnight-gold', name: 'Midnight Gold', colors: { primary: '#f5c542' }, preview: 'linear-gradient(135deg,#0a0e19,#1c2542)', isLight: false },
];

export const BUILT_IN_TEMPLATES = TEMPLATES.filter((template) => !template.isDynamic && !template.isGenerative);
