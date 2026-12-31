/* The product: the only file besides scenes.js that a new film changes. Bramblo is invented */
export const product = {
  name: 'Bramblo',
  claim: 'Every order in its place.',
  small: ['A demo film', 'Not a real product'], // end card: a date, an address
  /* stop: the colour of the full stop after a headline. ui: overrides for the drawn screens, see C in ui.js */
  colors: { ground: '#000000', ink: '#f5f5f7', soft: '#a1a1a6', accent: '#16a37f', stop: '#16a37f', logo: ['#1cc79b', '#0e8a6a'], ui: {} },
  /* the d of every path of the logo; box and height come from its viewBox */
  logo: { box: 100, height: 100, paths: ['M14 66A18 18 0 1 0 50 66A18 18 0 1 0 14 66Z', 'M50 66A18 18 0 1 0 86 66A18 18 0 1 0 50 66Z', 'M32 38A18 18 0 1 0 68 38A18 18 0 1 0 32 38Z', 'M70 22C70 10 80 4 94 4C94 16 86 24 70 22Z'] },
  /* what the cubes stand for: a colour and an icon from icons.js, or a short text */
  kinds: { books: { color: '#2f6df6', icon: 'book' }, plants: { color: '#16a37f', icon: 'leaf' }, mugs: { color: '#f0a014', icon: 'cup' } },
};
