// colabroom.com/show: on to the app's own page at once, keeping whatever
// followed the address (a typed code, a link's secret after the #). The
// page's refresh tag does the same, without the extras, where no script runs.
location.replace('https://app.colabroom.com/show' + location.search + location.hash);
