/* Navigationsleiste – Verhalten (wie in der Büro App, vereinfacht):
   Einklappen (localStorage „docutago-nav“), Hell/Dunkel („actago-theme“),
   auf schmalen Fenstern das Blatt von links (Menüknopf, Schleier, Escape). */
(function () {
  'use strict';
  var html = document.documentElement;

  function speichern(schluessel, wert) {
    try { localStorage.setItem(schluessel, wert); } catch (e) { /* privates Fenster */ }
  }

  var SONNE = '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';
  var MOND = '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>';

  function themeZeichnen() {
    var dunkel = html.getAttribute('data-theme') === 'dark';
    document.querySelectorAll('.nl-theme').forEach(function (t) {
      t.innerHTML = (dunkel ? SONNE : MOND) + '<span>' + (dunkel ? 'Helles Design' : 'Dunkles Design') + '</span>';
      t.title = dunkel ? 'Helles Design' : 'Dunkles Design';
      t.setAttribute('aria-label', t.title);
    });
  }

  function blattZu() { html.classList.remove('nl-offen'); }

  document.addEventListener('click', function (e) {
    var ziel = e.target.closest ? e.target : null;
    if (!ziel) return;
    if (ziel.closest('.nl-theme')) {
      var neu = html.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      speichern('actago-theme', neu);
      html.setAttribute('data-theme', neu);
      themeZeichnen();
    } else if (ziel.closest('.nl-einklappen')) {
      var zu = html.getAttribute('data-nav') !== 'zu';
      html.setAttribute('data-nav', zu ? 'zu' : 'auf');
      speichern('docutago-nav', zu ? 'zu' : 'auf');
    } else if (ziel.closest('.nl-menue')) {
      html.classList.toggle('nl-offen');
    } else if (ziel.closest('.nl-schleier') || (ziel.closest('.navleiste a') && html.classList.contains('nl-offen'))) {
      blattZu();
    }
  });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') blattZu(); });
  window.addEventListener('resize', function () { if (window.innerWidth > 900) blattZu(); });

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', themeZeichnen);
  else themeZeichnen();
})();
