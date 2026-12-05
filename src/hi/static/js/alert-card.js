(function() {

    window.Hi = window.Hi || {};

    /*
      ALERT CARD

      - Client side of the alert banner (alert/panes/alert_banner*.html).
      - The server renders the banner content without anything that
        varies with the current time, so the status poll's hash check
        replaces it only when the alert list changes. Alert ages are
        <time> elements whose text is rendered here, from their datetime
        attribute, and refreshed on a timer. Only text changes, so the
        banner's structure, focus and animations are left alone.
      - Ages are measured against the server's clock when the status poll
        has reported it, so a console with a skewed clock still shows
        correct ages.
      - The content element is replaced wholesale (status poll and
        acknowledge response), so this module observes the persistent
        container and re-renders ages whenever its child is replaced.
    */

    const RelativeTimeSelector = 'time.hi-relative-time';
    const RefreshIntervalMs = 5 * 1000;
    const MsPerMinute = 60 * 1000;
    const MsPerHour = 60 * MsPerMinute;

    const relativeTimeFormat = new Intl.RelativeTimeFormat(
        document.documentElement.lang || 'en', { numeric: 'always' } );

    const HiAlertCard = {
        init: function() {
            const container = document.getElementById( Hi.ALERT_BANNER_CONTAINER_ID );
            if ( ! container ) {
                return;
            }
            renderAges( container );
            new MutationObserver( function() { renderAges( container ); } )
                .observe( container, { childList: true } );
            setInterval( function() { renderAges( container ); }, RefreshIntervalMs );
        },
        formatAge: formatAge,
    };

    window.Hi.alertCard = HiAlertCard;

    document.addEventListener( 'DOMContentLoaded', HiAlertCard.init );

    function formatAge( elapsedMs ) {
        if ( elapsedMs < MsPerMinute ) {
            return 'just now';
        }
        if ( elapsedMs < MsPerHour ) {
            return relativeTimeFormat.format( -Math.floor( elapsedMs / MsPerMinute ), 'minute' );
        }
        return relativeTimeFormat.format( -Math.floor( elapsedMs / MsPerHour ), 'hour' );
    }

    function serverNowMs() {
        const offsetMs = ( Hi.status && Hi.status.getServerTimeOffsetMs )
              ? Hi.status.getServerTimeOffsetMs() : 0;
        return Date.now() + offsetMs;
    }

    function renderAges( container ) {
        const nowMs = serverNowMs();
        container.querySelectorAll( RelativeTimeSelector ).forEach( function( timeElement ) {
            const startMs = Date.parse( timeElement.getAttribute( 'datetime' ));
            if ( isNaN( startMs )) {
                return;
            }
            const text = formatAge( nowMs - startMs );
            if ( timeElement.textContent !== text ) {
                timeElement.textContent = text;
            }
        });
    }

})();
