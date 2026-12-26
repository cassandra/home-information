/*
  Entity Control Popover

  Shows the control popover the server inserts into its container (see
  location/panes/entity_control_popover.html) beside the tapped item,
  keeps it there as the view changes (resize, zoom, rotation), and closes
  it with its close button, a tap elsewhere, Escape, a modal opening, its
  item leaving the visible view, or on its own after a completed action.

  The server decides when a popover appears; this module only places
  and dismisses it. A popover is shown once: content already marked as
  shown, which can only come back by restoring an earlier copy of the
  page (e.g., auto-view reverting to a cached view), is stale and is
  closed rather than shown again.
*/

(function() {

    window.Hi = window.Hi || {};

    var CONTAINER_ID = 'hi-entity-control-popover';
    var CONTENT_SELECTOR = '.hi-control-popover-content';
    var PATH_BADGE_SELECTOR = '.hi-control-badge-path';
    var SHOWN_ATTR = 'data-shown';
    var SENDING_LABEL_ATTR = 'data-sending-label';
    var IDLE_LABEL_ATTR = 'data-idle-label';
    var VIEW_GEOMETRY_ATTRIBUTES = [ 'viewBox', 'transform', 'style' ];
    var CLOSE_BUTTON_SELECTOR = '.hi-control-popover-close';
    var GAP_PX = 8;
    var MAX_ANCHOR_OFFSET_PX = 45;
    var EDGE_MARGIN_PX = 4;

    var gShownContent = null;
    var gCloseTimer = null;
    var gViewObserver = null;

    /* Top-left for the popover: centered below the anchor, or above it
       when there is no room below, and kept within the viewport. All
       values are in client (viewport) pixels. */
    function computePosition( anchorRect, popoverSize, viewportSize ) {
        var centerX = anchorRect.left + ( anchorRect.width / 2 );
        var centerY = anchorRect.top + ( anchorRect.height / 2 );
        var offset = Math.min( anchorRect.height / 2, MAX_ANCHOR_OFFSET_PX ) + GAP_PX;

        var top = centerY + offset;
        if ( top + popoverSize.height > viewportSize.height - EDGE_MARGIN_PX ) {
            top = centerY - offset - popoverSize.height;
        }
        var left = centerX - ( popoverSize.width / 2 );
        var maxLeft = viewportSize.width - popoverSize.width - EDGE_MARGIN_PX;
        return {
            left: Math.max( EDGE_MARGIN_PX, Math.min( left, maxLeft )),
            top: Math.max( EDGE_MARGIN_PX, top ),
        };
    }

    /* An area's or line's own extent can be far larger than the spot the
       user tapped; its badge is where the eye already is. */
    function anchorElement( item ) {
        return item.querySelector( PATH_BADGE_SELECTOR ) || item;
    }

    function getContainer() {
        return document.getElementById( CONTAINER_ID );
    }

    function close() {
        clearTimeout( gCloseTimer );
        gCloseTimer = null;
        stopWatchingView();
        gShownContent = null;
        var container = getContainer();
        if ( ! container ) { return; }
        container.hidden = true;
        container.innerHTML = '';
    }

    function show() {
        var container = getContainer();
        if ( ! container ) { return; }
        var content = container.querySelector( CONTENT_SELECTOR );
        if ( ! content ) {
            // Anything else here (e.g., an error page from a failed
            // request) is not a popover.
            close();
            return;
        }
        if ( content === gShownContent ) { return; }
        if ( content.hasAttribute( SHOWN_ATTR )) {
            close();
            return;
        }
        clearTimeout( gCloseTimer );
        gCloseTimer = null;
        if ( ! place( container, content )) {
            close();
            return;
        }
        content.setAttribute( SHOWN_ATTR, '' );
        gShownContent = content;
        watchView( content );

        var closeAfterMs = parseInt( content.getAttribute( 'data-close-after-ms' ), 10 );
        if ( closeAfterMs > 0 ) {
            gCloseTimer = setTimeout( close, closeAfterMs );
        }
    }

    function isWithin( rect, bounds ) {
        var centerX = rect.left + ( rect.width / 2 );
        var centerY = rect.top + ( rect.height / 2 );
        return (( centerX >= bounds.left ) && ( centerX <= bounds.right )
                && ( centerY >= bounds.top ) && ( centerY <= bounds.bottom ));
    }

    /* Shows the container beside the content's item. Returns false if
       the item is no longer in the page or not within the visible view. */
    function place( container, content ) {
        var item = document.getElementById( content.getAttribute( 'data-item-html-id' ));
        if ( ! item ) { return false; }
        var anchorRect = anchorElement( item ).getBoundingClientRect();
        if ( item.ownerSVGElement
             && ! isWithin( anchorRect, item.ownerSVGElement.getBoundingClientRect() )) {
            return false;
        }
        container.style.visibility = 'hidden';
        container.hidden = false;
        var position = computePosition(
            anchorRect,
            { width: container.offsetWidth, height: container.offsetHeight },
            { width: window.innerWidth, height: window.innerHeight }
        );
        container.style.left = position.left + 'px';
        container.style.top = position.top + 'px';
        container.style.visibility = '';
        return true;
    }

    /* Keeps the popover beside its item whenever the view's geometry
       changes: zoom by wheel, key or pinch, rotation, or the re-fit
       after a resize. Watching the view itself covers every way of
       changing it without knowing about any of them. */
    function watchView( content ) {
        stopWatchingView();
        var item = document.getElementById( content.getAttribute( 'data-item-html-id' ));
        var svg = item && item.ownerSVGElement;
        if ( ! svg ) { return; }
        gViewObserver = new MutationObserver( followItem );
        gViewObserver.observe( svg, { attributes: true, attributeFilter: VIEW_GEOMETRY_ATTRIBUTES });
    }

    function stopWatchingView() {
        if ( gViewObserver ) {
            gViewObserver.disconnect();
            gViewObserver = null;
        }
    }

    function followItem() {
        if ( ! isOpen() ) { return; }
        var container = getContainer();
        if ( ! container || ! place( container, gShownContent )) {
            close();
        }
    }

    function isOpen() {
        return Boolean( gShownContent );
    }

    function handlePointerDown( event ) {
        if ( ! isOpen() ) { return; }
        var container = getContainer();
        if ( container && container.contains( event.target )) { return; }
        close();
    }

    function handleKeyDown( event ) {
        if ( isOpen() && ( event.key === 'Escape' )) {
            close();
        }
    }

    /* Shows the action as in progress and prevents sending it twice.
       A response replaces the content; if none arrives (e.g., the
       server is unreachable), restoreSendingButton undoes this. */
    function handleSubmit( event ) {
        var container = getContainer();
        if ( ! container || ! container.contains( event.target )) { return; }
        var button = event.target.querySelector( '[' + SENDING_LABEL_ATTR + ']' );
        if ( ! button ) { return; }
        button.setAttribute( IDLE_LABEL_ATTR, button.textContent );
        button.textContent = button.getAttribute( SENDING_LABEL_ATTR );
        button.disabled = true;
    }

    function restoreSendingButton() {
        var container = getContainer();
        if ( ! container ) { return; }
        var button = container.querySelector( '[' + IDLE_LABEL_ATTR + ']' );
        if ( ! button ) { return; }
        button.textContent = button.getAttribute( IDLE_LABEL_ATTR );
        button.removeAttribute( IDLE_LABEL_ATTR );
        button.disabled = false;
    }

    function closeIfOpen() {
        if ( isOpen() ) { close(); }
    }

    window.Hi.entityControlPopover = {
        show: show,
        close: close,
        computePosition: computePosition,
    };

    $( document ).ready( function() {
        // Capture phase: the location view's pointer handlers capture the
        // pointer and stop propagation, so a bubbling listener would miss
        // taps (and pan/pinch starts) on the view. Nothing here prevents
        // or stops the event.
        document.addEventListener( 'pointerdown', handlePointerDown, true );
        // Capture phase too: antinode's own submit handler, on body,
        // stops the event from bubbling further.
        document.addEventListener( 'submit', handleSubmit, true );
        document.addEventListener( 'keydown', handleKeyDown );
        window.addEventListener( 'resize', followItem );
        $( document ).on( 'show.bs.modal', closeIfOpen );
        // Runs after any response has been applied: by then a reply has
        // replaced the content, so only an unanswered request is left.
        $( document ).on( 'ajaxComplete', restoreSendingButton );
        $( document ).on( 'click', '#' + CONTAINER_ID + ' ' + CLOSE_BUTTON_SELECTOR, close );

        show();
        if ( window.AN && typeof window.AN.addAfterAsyncRenderFunction === 'function' ) {
            window.AN.addAfterAsyncRenderFunction( show );
        }
    });

})();
