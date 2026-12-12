(function () {
    var GA_ID = 'G-STY5G3WBEQ';

    var loader = document.createElement('script');
    loader.async = true;
    loader.src = 'https://www.googletagmanager.com/gtag/js?id=' + GA_ID;
    document.head.appendChild(loader);

    window.dataLayer = window.dataLayer || [];
    function gtag() { window.dataLayer.push(arguments); }
    window.gtag = gtag;

    gtag('js', new Date());
    // Keep collection and library choices out of the page location and
    // same-site referrer supplied to analytics.
    const page = new URL(location.href);
    page.hash = '';
    page.searchParams.delete('need');
    page.searchParams.delete('topic');
    const referrer = document.referrer ? new URL(document.referrer) : null;
    if (referrer?.origin === location.origin) {
        referrer.search = '';
        referrer.hash = '';
    }
    gtag('config', GA_ID, { page_location: page.href, page_referrer: referrer?.href || '' });
})();
