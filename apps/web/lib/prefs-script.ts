export const THEME_KEY = "klynt.theme";
export const DENSITY_KEY = "klynt.density";

/** Runs in <head> before the page paints, so a saved light theme never flashes dark. */
export const PREFS_BOOTSTRAP = `(function(){try{var d=document.documentElement;
var t=localStorage.getItem("${THEME_KEY}");if(t==="light"||t==="dark")d.dataset.theme=t;
var n=localStorage.getItem("${DENSITY_KEY}");if(n==="compact"||n==="comfortable")d.dataset.density=n;}catch(e){}})();`;
