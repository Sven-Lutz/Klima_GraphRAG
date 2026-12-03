"use strict";
// Shared current-route semantics; this product has one light theme.
for(const link of document.querySelectorAll('nav a[href]')) {
  if(new URL(link.href,location.href).pathname === location.pathname) link.setAttribute('aria-current','page');
}
