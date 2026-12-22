/** Durée du roulement d'un dé, avant qu'il montre son résultat. */
export const ROLL_MS = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 1000;
