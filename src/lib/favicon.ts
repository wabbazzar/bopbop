// Keep one tab icon. Installed app icons are independent of transient activity.
export function setTabBusy(busy: boolean) {
  const icon = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
  const href = busy ? '/bopbop-busy.svg' : '/bopbop.svg';
  if (icon && icon.getAttribute('href') !== href) icon.setAttribute('href', href);
}
