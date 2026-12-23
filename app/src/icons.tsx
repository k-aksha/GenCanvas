const PATHS = {
  mic: 'M12 3a3 3 0 00-3 3v5a3 3 0 006 0V6a3 3 0 00-3-3zM5.500 11a6.500 6.500 0 0013 0M12 17.500V21', chat: 'M5 5h14v11h-8l-4 4v-4H5zM9 10.500h6', file: 'M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6',
  back: 'M19 12H5M11 6l-6 6 6 6', next: 'M9 6l6 6-6 6',
  settings: 'M10.5 5.6L10.7 3.1L13.3 3.1L13.5 5.6L15.4 6.4L17.4 4.8L19.2 6.6L17.6 8.6L18.4 10.5L20.9 10.7L20.9 13.3L18.4 13.5L17.6 15.4L19.2 17.4L17.4 19.2L15.4 17.6L13.5 18.4L13.3 20.9L10.7 20.9L10.5 18.4L8.6 17.6L6.6 19.2L4.8 17.4L6.4 15.4L5.6 13.5L3.1 13.3L3.1 10.7L5.6 10.5L6.4 8.6L4.8 6.6L6.6 4.8L8.6 6.4zM12 9.2a2.8 2.8 0 100 5.6 2.8 2.8 0 000-5.6z',
  blocks: 'M4 4h7v7H4zM4 15h7v5H4zM15 4h5v5h-5zM15 13h5v7h-5z',
  book: 'M12 7c-2-1.500-4.500-2-8-2v13c3.500 0 6 .5 8 2 2-1.500 4.500-2 8-2V5c-3.500 0-6 .5-8 2zM12 7v13',
  history: 'M4 12a8 8 0 102.500-5.800M4 4v4h4M12 8v4l3 2', chart: 'M4 20h16M7 20v-7M12 20V5M17 20v-10', text: 'M5 6h14M5 11h14M5 16h8', table: 'M4 5h16v14H4zM4 10h16M10 5v14',
  compass: 'M12 3a9 9 0 100 18 9 9 0 000-18zM15.500 8.500l-2 5-5 2 2-5z',
  search: 'M11 4a7 7 0 100 14 7 7 0 000-14zM16 16l4 4', collapse: 'M6 6l6 6-6 6M13 6l6 6-6 6',
  clip: 'M20 11l-8.5 8.5a5 5 0 01-7-7L13 4a3.3 3.3 0 014.700 4.700L9.300 17a1.700 1.700 0 01-2.400-2.400L14.500 7',
  close: 'M6 6l12 12M18 6L6 18', check: 'M5 12.500l4.500 4.500L19 7.500',
  plus: 'M12 3a9 9 0 100 18 9 9 0 000-18zM12 8v8M8 12h8', send: 'M5 4l15 8-15 8 3-8zM8 12h6',
};

export const Icon = ({name}: {name: keyof typeof PATHS}) => (
  <svg className={`i i-${name}`} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={PATHS[name]} /></svg>
);
