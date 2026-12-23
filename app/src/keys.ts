/** Key names as they are printed on the keyboard of the system the page is opened on. */
type Nav = {platform?: string; userAgent?: string; userAgentData?: {platform?: string}};
export const isApple = (n: Nav) => /mac|iphone|ipad/i.test(n.userAgentData?.platform || n.platform || n.userAgent || '');

/** The guides are written with the names used on Windows and Linux, and the Mac name in brackets. The app shows only the one that applies. */
export function keysIn(text: string, apple: boolean) {
  const plain = text.replace(/ \(Option(?: and [A-Z])? on a Mac\)/g, '');
  return apple ? plain.replace(/\bAlt\b/g, 'Option').replace(/\bpress Enter\b/g, 'press Return') : plain;
}

export const APPLE = typeof navigator !== 'undefined' && isApple(navigator as Nav);
export const ALT = APPLE ? 'Option' : 'Alt';
export const ENTER = APPLE ? 'Return' : 'Enter';
/** A phone or tablet used by finger: naming keys would only confuse. */
export const TOUCH = typeof matchMedia !== 'undefined' && matchMedia('(hover: none) and (pointer: coarse)').matches;
