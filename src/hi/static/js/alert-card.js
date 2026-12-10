(function() {

    window.Hi = window.Hi || {};

    /*
      ALERT CARD

      - Client side of the alert banner (alert/panes/alert_banner*.html).
      - The server renders the banner content without anything that
        varies between renders, so the status poll's hash check replaces
        it only when the alert list changes. The content element is then
        replaced wholesale (status poll and acknowledge response); this
        module observes the persistent container to react to that.
      - Alert ages are <time> elements whose text is rendered here, from
        their datetime attribute, and refreshed on a timer. Only text
        changes, so the banner's structure, focus and animations are left
        alone. Ages are measured against the server's clock when the
        status poll has reported it, so a skewed console clock still
        shows correct ages.
      - Minimized and expanded ("+N more") states are classes on the
        persistent container, so they survive content replacement. The
        markup for every state is server-rendered; CSS shows the right
        parts.
      - Alerts not seen before restore a minimized card and are announced
        to screen readers. The first content after page load sets the
        baseline and is not announced.
      - Visibility is a class on the container too (not CSS :has(), which
        older wall tablets lack).
      - A content replace drops keyboard focus held inside it (e.g., on
        Acknowledge, or on View when the details modal closes after an
        acknowledge). Focus that was lost that way, and only that, goes
        back to the equivalent control, else the card's View or the pill.
    */

    const AlertIdAttr = 'data-alert-id';
    const AlertSummaryAttr = 'data-alert-summary';
    const AlertActionAttr = 'data-alert-action';
    const AnnouncerSelector = '[data-alert-announcer]';
    const RelativeTimeSelector = 'time.hi-relative-time';
    const PrimaryActionSelector = '.hi-alert-card .hi-alert-btn-primary';
    const PillSelector = '.hi-alert-pill';
    const MoreToggleSelector = '.hi-alert-more-toggle';
    const AlertControlSelectors = [ '.hi-alert-btn-primary', '.hi-alert-btn-ack' ];
    const ModalSelector = '.modal';
    const SidePanelSelector = '.hi-side';
    const MinimizedClass = 'is-minimized';
    const ExpandedClass = 'is-expanded';
    const HasAlertsClass = 'has-alerts';
    const WithSidePanelClass = 'with-side-panel';

    const RefreshIntervalMs = 5 * 1000;
    const MsPerMinute = 60 * 1000;
    const MsPerHour = 60 * MsPerMinute;
    const MsPerDay = 24 * MsPerHour;

    const relativeTimeFormat = new Intl.RelativeTimeFormat(
        document.documentElement.lang || 'en', { numeric: 'always' } );

    let gContainer = null;
    let gAnnouncer = null;
    let gKnownAlertIds = null;  // Null until the first content arrives.
    let gLastFocusedElement = null;

    const HiAlertCard = {
        init: function() {
            gContainer = document.getElementById( Hi.ALERT_BANNER_CONTAINER_ID );
            if ( ! gContainer ) {
                return;
            }
            gAnnouncer = document.querySelector( AnnouncerSelector );
            if ( document.querySelector( SidePanelSelector )) {
                gContainer.classList.add( WithSidePanelClass );
            }
            gContainer.addEventListener( 'click', handleClick );
            gContainer.addEventListener( 'focusin', handleFocusIn );
            gContainer.addEventListener( 'focusout', handleFocusOut );
            $( document ).on( 'hidden.bs.modal', restoreLostFocus );
            new MutationObserver( handleContentReplaced )
                .observe( gContainer, { childList: true } );
            setInterval( renderAges, RefreshIntervalMs );
            renderAges();
        },
        formatAge: formatAge,
    };

    window.Hi.alertCard = HiAlertCard;

    document.addEventListener( 'DOMContentLoaded', HiAlertCard.init );

    function handleClick( event ) {
        const actionElement = event.target.closest( `[${AlertActionAttr}]` );
        if ( ! actionElement || ! gContainer.contains( actionElement )) {
            return;
        }
        const action = actionElement.getAttribute( AlertActionAttr );
        if ( action === 'minimize' ) {
            gContainer.classList.add( MinimizedClass );
            focusFirst( PillSelector );
        } else if ( action === 'restore' ) {
            gContainer.classList.remove( MinimizedClass );
            focusFirst( PrimaryActionSelector );
        } else if ( action === 'toggle-more' ) {
            gContainer.classList.toggle( ExpandedClass );
            syncExpandedState();
        }
    }

    function handleContentReplaced() {
        renderAges();

        const alertElements = Array.from( gContainer.querySelectorAll( `[${AlertIdAttr}]` ));
        const newAlertElements = gKnownAlertIds
              ? alertElements.filter( function( element ) {
                  return ! gKnownAlertIds.has( element.getAttribute( AlertIdAttr ));
              })
              : [];
        gKnownAlertIds = new Set( alertElements.map( function( element ) {
            return element.getAttribute( AlertIdAttr );
        }));

        gContainer.classList.toggle( HasAlertsClass, alertElements.length > 0 );
        if ( alertElements.length === 0 ) {
            gContainer.classList.remove( MinimizedClass, ExpandedClass );
            if ( gAnnouncer ) {
                gAnnouncer.textContent = '';
            }
        }
        if ( newAlertElements.length > 0 ) {
            gContainer.classList.remove( MinimizedClass );
            announce( newAlertElements );
        }
        syncExpandedState();
        restoreLostFocus();
    }

    function handleFocusIn( event ) {
        gLastFocusedElement = event.target;
    }

    // Forget the element once focus has really moved on. Deferred, so an
    // element removed by a content replace (some browsers fire focusout
    // then) is kept for restoreLostFocus. Focus moving into a modal opened
    // from the card is kept too: acknowledging there replaces the content.
    function handleFocusOut( event ) {
        const element = event.target;
        setTimeout( function() {
            if ( gLastFocusedElement !== element || ! element.isConnected ) {
                return;
            }
            const activeElement = document.activeElement;
            if ( activeElement && activeElement !== document.body
                 && ( gContainer.contains( activeElement ) || activeElement.closest( ModalSelector ))) {
                return;
            }
            gLastFocusedElement = null;
        });
    }

    function restoreLostFocus() {
        const lostElement = gLastFocusedElement;
        if ( ! lostElement || lostElement.isConnected ) {
            return;
        }
        const activeElement = document.activeElement;
        if ( activeElement && activeElement !== document.body ) {
            return;
        }
        gLastFocusedElement = null;
        const candidates = [ equivalentElement( lostElement ), defaultFocusElement() ];
        for ( const candidate of candidates ) {
            if ( candidate ) {
                candidate.focus();
                if ( document.activeElement === candidate ) {
                    return;
                }
            }
        }
    }

    // The same control in the new content: by action, or by alert and role.
    function equivalentElement( element ) {
        const action = element.getAttribute( AlertActionAttr );
        if ( action ) {
            return gContainer.querySelector( `[${AlertActionAttr}="${action}"]` );
        }
        const alertElement = element.closest( `[${AlertIdAttr}]` );
        const controlSelector = AlertControlSelectors.find( function( selector ) {
            return element.matches( selector );
        });
        if ( ! alertElement || ! controlSelector ) {
            return null;
        }
        const alertId = CSS.escape( alertElement.getAttribute( AlertIdAttr ));
        return gContainer.querySelector( `[${AlertIdAttr}="${alertId}"] ${controlSelector}` );
    }

    function defaultFocusElement() {
        const selector = gContainer.classList.contains( MinimizedClass )
              ? PillSelector : PrimaryActionSelector;
        return gContainer.querySelector( selector );
    }

    // The server renders the "+N more" list collapsed; reflect the
    // container's state, and drop it once there is nothing to expand.
    function syncExpandedState() {
        const moreToggle = gContainer.querySelector( MoreToggleSelector );
        if ( ! moreToggle ) {
            gContainer.classList.remove( ExpandedClass );
            return;
        }
        moreToggle.setAttribute( 'aria-expanded',
                                 String( gContainer.classList.contains( ExpandedClass )));
    }

    function announce( alertElements ) {
        if ( ! gAnnouncer ) {
            return;
        }
        gAnnouncer.textContent = alertElements.map( function( element ) {
            return element.getAttribute( AlertSummaryAttr );
        }).join( '. ' );
    }

    function focusFirst( selector ) {
        const element = gContainer.querySelector( selector );
        if ( element ) {
            element.focus();
        }
    }

    function formatAge( elapsedMs ) {
        if ( elapsedMs < MsPerMinute ) {
            return 'just now';
        }
        if ( elapsedMs < MsPerHour ) {
            return relativeTimeFormat.format( -Math.floor( elapsedMs / MsPerMinute ), 'minute' );
        }
        if ( elapsedMs < MsPerDay ) {
            return relativeTimeFormat.format( -Math.floor( elapsedMs / MsPerHour ), 'hour' );
        }
        return relativeTimeFormat.format( -Math.floor( elapsedMs / MsPerDay ), 'day' );
    }

    function serverNowMs() {
        const offsetMs = ( Hi.status && Hi.status.getServerTimeOffsetMs )
              ? Hi.status.getServerTimeOffsetMs() : 0;
        return Date.now() + offsetMs;
    }

    function renderAges() {
        const nowMs = serverNowMs();
        gContainer.querySelectorAll( RelativeTimeSelector ).forEach( function( timeElement ) {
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
