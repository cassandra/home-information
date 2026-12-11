// Full-screen toggle for single-camera live views and event history clips.
//
// Templates opt a ``.video-container`` in by carrying the
// ``data-video-fullscreen`` marker and including
// ``console/panes/video_fullscreen_button.html``. The JS alone owns
// ``data-video-fullscreen-state`` (``native`` or ``fallback``); its
// absence means the container is not full screen. Clicking the toggle
// expands the container itself (not just its inner <video>/<img>) so all
// overlaid status badges, spinner, fallback reasons, and replay controls
// remain visible in full screen.
//
// Mechanism:
// - Uses the standard Fullscreen API on the container when supported.
//   Accepted trade-off: while native full screen is active, the browser
//   top layer renders only the full-screen container subtree, so alert
//   banners, alert modals, and the console lock overlay are hidden
//   (alert audio still plays).
// - Where element full screen is unavailable (notably iPhone Safari) or
//   rejected, falls back to a fixed-position CSS viewport fill toggled
//   through the same state attribute.
//
// All DOM lookups happen on demand via delegated events and lifecycle
// reconciliation so async MAIN re-renders and live player instances are
// never cached across swaps or disturbed during transitions.

(function() {
    'use strict';

    window.Hi = window.Hi || {};

    const CONTAINER_ATTR = 'data-video-fullscreen';
    const STATE_ATTR = 'data-video-fullscreen-state';
    const TOGGLE_ATTR = 'data-video-fullscreen-toggle';
    const OPEN_ROOT_CLASS = 'hi-video-fullscreen-open';

    const MODE = {
        NATIVE   : 'native',
        FALLBACK : 'fallback',
    };

    const LABEL_ENTER = 'Enter full screen';
    const LABEL_EXIT = 'Exit full screen';

    const CONTAINER_SELECTOR = '[' + CONTAINER_ATTR + ']';
    const ACTIVE_CONTAINER_SELECTOR = '[' + STATE_ATTR + ']';
    const TOGGLE_SELECTOR = '[' + TOGGLE_ATTR + ']';

    class VideoFullscreenController {

        constructor( options = {} ) {
            this.doc = options.document || document;
            this.rootElement = options.rootElement || this.doc.documentElement;
            this.activeContainer = null;
            this.activeMode = null;
            this._transitionSeq = 0;
            this._fallbackObserver = null;
        }

        isNativeSupported( container ) {
            return Boolean(
                this.doc.fullscreenEnabled
                && container
                && typeof container.requestFullscreen === 'function'
                && typeof this.doc.exitFullscreen === 'function'
            );
        }

        isActive() {
            return this.activeContainer !== null;
        }

        toggle( container ) {
            if ( ! container || ! container.isConnected ) {
                return Promise.resolve();
            }
            if ( this._isActiveContainer( container )) {
                this.exit();
                return Promise.resolve();
            }
            return this.enter( container );
        }

        enter( container ) {
            if ( ! container || ! container.isConnected ) {
                return Promise.resolve();
            }
            // Clear any earlier CSS fallback state (including another container)
            // before starting a new full-screen session.
            if ( this.activeMode === MODE.FALLBACK && this.activeContainer !== container ) {
                this._clearState();
            }

            const seq = ++this._transitionSeq;
            if ( this.isNativeSupported( container )) {
                return this._enterNative( container, seq );
            }
            this._setContainerState( container, MODE.FALLBACK );
            return Promise.resolve();
        }

        exit() {
            this._transitionSeq += 1;
            const wasNative = ( this.activeMode === MODE.NATIVE );
            const fsEl = this._getFullscreenElement();
            this._clearState();

            if (( wasNative || ( fsEl && this._isManagedContainer( fsEl )))
                && typeof this.doc.exitFullscreen === 'function' ) {
                try {
                    const result = this.doc.exitFullscreen();
                    if ( result && typeof result.catch === 'function' ) {
                        result.catch( () => {} );
                    }
                } catch ( err ) {
                    // Browser may have already left full screen (e.g., on detach).
                }
            }
        }

        handleClick( event ) {
            if ( ! event || ! ( event.target instanceof Element )) {
                return;
            }
            const toggleButton = event.target.closest( TOGGLE_SELECTOR );
            if ( ! toggleButton ) {
                return;
            }
            const container = toggleButton.closest( CONTAINER_SELECTOR );
            if ( ! container ) {
                return;
            }
            event.preventDefault();
            event.stopPropagation();
            this.toggle( container );
        }

        handleFullscreenChange() {
            const fsEl = this._getFullscreenElement();
            if ( fsEl && this._isManagedContainer( fsEl )) {
                if ( this.activeContainer && this.activeContainer !== fsEl ) {
                    this._resetContainer( this.activeContainer );
                }
                this._setContainerState( fsEl, MODE.NATIVE );
                return;
            }
            // Sync exit from Esc, system gesture, detachment, or an inner
            // element (e.g., <video controls> native full-screen button).
            if ( this.activeMode !== MODE.FALLBACK ) {
                this._clearState();
            }
        }

        handleKeydown( event ) {
            if ( ! event || event.key !== 'Escape' || this.activeMode !== MODE.FALLBACK ) {
                return;
            }
            // Leave Escape to a Bootstrap modal if one opened above fallback.
            if ( typeof this.doc.querySelector === 'function'
                 && this.doc.querySelector( '.modal.show' )) {
                return;
            }
            event.preventDefault();
            this.exit();
        }

        closeWithin( scope ) {
            const scopeEl = ( scope && scope.jquery ) ? scope[ 0 ] : scope;
            if ( ! scopeEl ) {
                return;
            }
            if ( this.activeContainer && this._scopeContains( scopeEl, this.activeContainer )) {
                this.exit();
            }
            if ( typeof scopeEl.querySelectorAll === 'function' ) {
                scopeEl.querySelectorAll( ACTIVE_CONTAINER_SELECTOR ).forEach(
                    ( element ) => this._resetContainer( element )
                );
            }
            if ( this.activeMode !== MODE.FALLBACK && this.rootElement ) {
                this.rootElement.classList.remove( OPEN_ROOT_CLASS );
            }
        }

        reconcile() {
            if ( this.activeContainer && ! this.activeContainer.isConnected ) {
                this._clearState();
            }
            if ( typeof this.doc.querySelectorAll === 'function' ) {
                this.doc.querySelectorAll( ACTIVE_CONTAINER_SELECTOR ).forEach( ( element ) => {
                    if ( element !== this.activeContainer ) {
                        this._resetContainer( element );
                    }
                });
            }
            if ( this.activeMode !== MODE.FALLBACK && this.rootElement ) {
                this.rootElement.classList.remove( OPEN_ROOT_CLASS );
            }
        }

        _enterNative( container, seq ) {
            try {
                const result = container.requestFullscreen();
                if ( result && typeof result.then === 'function' ) {
                    return result.then(
                        () => {
                            if ( seq === this._transitionSeq
                                 && container.isConnected
                                 && this._getFullscreenElement() === container ) {
                                this._setContainerState( container, MODE.NATIVE );
                            }
                        },
                        () => {
                            if ( seq === this._transitionSeq && container.isConnected ) {
                                this._setContainerState( container, MODE.FALLBACK );
                            }
                        }
                    );
                }
                if ( this._getFullscreenElement() === container ) {
                    this._setContainerState( container, MODE.NATIVE );
                }
                return Promise.resolve();
            } catch ( err ) {
                if ( container.isConnected ) {
                    this._setContainerState( container, MODE.FALLBACK );
                }
                return Promise.resolve();
            }
        }

        _isActiveContainer( container ) {
            if ( this.activeContainer === container ) {
                return true;
            }
            return container.hasAttribute( STATE_ATTR );
        }

        _isManagedContainer( element ) {
            return Boolean( element && typeof element.hasAttribute === 'function'
                            && element.hasAttribute( CONTAINER_ATTR ));
        }

        _getFullscreenElement() {
            return this.doc.fullscreenElement || null;
        }

        _scopeContains( scopeEl, target ) {
            return scopeEl === target
                || ( typeof scopeEl.contains === 'function' && scopeEl.contains( target ));
        }

        _setContainerState( container, mode ) {
            if ( this.activeContainer && this.activeContainer !== container ) {
                this._resetContainer( this.activeContainer );
            }
            this.activeContainer = container;
            this.activeMode = mode;
            container.setAttribute( STATE_ATTR, mode );
            this._updateToggleButton( container, true );
            if ( this.rootElement ) {
                this.rootElement.classList.toggle( OPEN_ROOT_CLASS, mode === MODE.FALLBACK );
            }
            if ( mode === MODE.FALLBACK ) {
                this._startFallbackObserver();
            } else {
                this._stopFallbackObserver();
            }
        }

        _clearState() {
            this._stopFallbackObserver();
            if ( this.activeContainer ) {
                this._resetContainer( this.activeContainer );
            }
            this.activeContainer = null;
            this.activeMode = null;
            if ( this.rootElement ) {
                this.rootElement.classList.remove( OPEN_ROOT_CLASS );
            }
        }

        // Watches for non-antinode DOM replacements (such as auto-view revert)
        // only while CSS fallback is active, clearing scroll-lock on detach.
        _startFallbackObserver() {
            this._stopFallbackObserver();
            const observeTarget = this.doc.body || this.rootElement;
            if ( typeof MutationObserver !== 'function' || ! observeTarget ) {
                return;
            }
            this._fallbackObserver = new MutationObserver( () => {
                if ( this.activeContainer && ! this.activeContainer.isConnected ) {
                    this._clearState();
                }
            });
            this._fallbackObserver.observe( observeTarget, { childList: true, subtree: true });
        }

        _stopFallbackObserver() {
            if ( this._fallbackObserver ) {
                this._fallbackObserver.disconnect();
                this._fallbackObserver = null;
            }
        }

        _resetContainer( container ) {
            container.removeAttribute( STATE_ATTR );
            this._updateToggleButton( container, false );
        }

        _updateToggleButton( container, isFullscreen ) {
            const button = container.querySelector( TOGGLE_SELECTOR );
            if ( ! button ) {
                return;
            }
            const label = isFullscreen ? LABEL_EXIT : LABEL_ENTER;
            button.setAttribute( 'aria-pressed', isFullscreen ? 'true' : 'false' );
            button.setAttribute( 'aria-label', label );
            button.setAttribute( 'title', label );
        }
    }

    const defaultController = new VideoFullscreenController();

    document.addEventListener( 'click', ( event ) => defaultController.handleClick( event ));
    document.addEventListener( 'fullscreenchange', () => defaultController.handleFullscreenChange() );
    document.addEventListener( 'keydown', ( event ) => defaultController.handleKeydown( event ));
    window.addEventListener( 'beforeunload', () => defaultController.exit() );
    window.addEventListener( 'pagehide', () => defaultController.exit() );

    function registerHook( hookName, fn ) {
        if ( typeof window.AN === 'object'
             && typeof window.AN[ hookName ] === 'function' ) {
            window.AN[ hookName ]( fn );
        }
    }
    registerHook( 'addBeforeContentRemovalFunction',
                  ( $subtree ) => defaultController.closeWithin( $subtree ));
    registerHook( 'addAfterAsyncRenderFunction', () => defaultController.reconcile() );
    registerHook( 'addAfterModalRenderFunction', () => defaultController.reconcile() );

    // Full screen is a brief-look feature, so it counts as user activity
    // and auto-view must not replace the content underneath it.
    // auto-view.js loads in a later bundle, hence the deferred lookup.
    function registerAutoViewSuppressor() {
        if ( window.Hi.autoView
             && typeof window.Hi.autoView.addSuppressor === 'function' ) {
            window.Hi.autoView.addSuppressor( () => defaultController.isActive() );
        }
    }
    if ( document.readyState === 'loading' ) {
        document.addEventListener( 'DOMContentLoaded', registerAutoViewSuppressor );
    } else {
        registerAutoViewSuppressor();
    }

    window.Hi.videoFullscreen = {
        MODE: MODE,
        VideoFullscreenController: VideoFullscreenController,
        controller: defaultController,
    };

})();
