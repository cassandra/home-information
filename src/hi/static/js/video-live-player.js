// Live Video Player
//
// Plays stream types that need a client-side protocol (currently
// VideoStreamType.GO2RTC) in the markup from
// console/panes/video_live_player.html. This module only sets
// ``data-state`` (and ``data-fallback-reason`` in the snapshot state)
// on the player element; the template holds all text and CSS shows the
// parts matching those attributes.
//
// Separate from the MJPEG <img> handling in video-timeline.js: these
// players stream over WebSockets, which do not count against the
// browser's per-host HTTP/1.1 connection limit that code manages.

(function() {
    'use strict';

    window.Hi = window.Hi || {};

    const PLAYER_SELECTOR = `[${Hi.VIDEO_LIVE_ATTR}]`;

    const PlayerState = {
        SUSPENDED    : 'suspended',
        CONNECTING   : 'connecting',
        LIVE         : 'live',
        RECONNECTING : 'reconnecting',
        SNAPSHOT     : 'snapshot',
        OFFLINE      : 'offline',
    };

    // Why a player shows snapshots instead of live video. The template
    // explains CODEC and UNREACHABLE; DEVICE is the device's own
    // configuration, so it goes unexplained.
    const FallbackReason = {
        CODEC       : 'codec',
        UNREACHABLE : 'unreachable',
        DEVICE      : 'device',
    };

    // DeviceCapability name: a device declared without it (e.g., an old
    // tablet that can't decode many streams) shows snapshots instead.
    const LIVE_VIDEO_CAPABILITY = 'live_video';

    const PlayerTiming = {
        // No video progress for this long, whether connecting or live,
        // ends the connection.
        PROGRESS_TIMEOUT_MS        : 10000,
        // Wait before each reconnect attempt; the last one repeats.
        RECONNECT_DELAYS_MS        : [ 1000, 2000, 4000, 8000, 15000 ],
        // Unreachable for this long: show snapshots while still retrying.
        SNAPSHOT_FALLBACK_AFTER_MS : 20000,
    };

    // Players just outside their scroll container's visible area keep
    // streaming, so scrolling doesn't reconnect them. The margin applies
    // to the observer's root, which must be that container: an ancestor
    // that scrolls clips its content before a viewport margin could.
    const IN_VIEW_ROOT_MARGIN = '200px';
    const SCROLL_ROOT_SELECTOR = '.scrollable-column, .modal';

    /*
      TRANSPORTS

      A transport plays one source URL into a <video> element:

        new Transport( videoElement, sourceUrl, listener )
        open()  : Starts connecting.
        close() : Releases everything it holds. No listener calls follow.

      It reports through the listener:

        onLive()             : Video is playing.
        onUnsupported()      : This browser can't decode the stream.
        onFailure( message ) : Anything else that ended the stream.

      Transports are chosen by the element's ``data-stream-type``, the
      string form of VideoStreamType.
    */

    // go2rtc WebSocket API wire values.
    const Go2rtcWire = {
        TYPE_MSE           : 'mse',
        TYPE_ERROR         : 'error',
        CODECS_NOT_MATCHED : 'codecs not matched',
    };

    // Video codecs offered to go2rtc, most preferred first, filtered by
    // what this browser can decode. No audio: players are muted.
    const GO2RTC_CANDIDATE_CODECS = [
        'avc1.640029',       // H.264 High 4.1
        'avc1.64002A',       // H.264 High 4.2
        'avc1.640033',       // H.264 High 5.1
        'hvc1.1.6.L153.B0',  // H.265 Main 5.1
    ];

    // Played video kept buffered, and how far behind the live edge
    // playback may fall before jumping forward.
    const MSE_BUFFER_KEEP_SECS = 10;
    const MSE_MAX_LATENCY_SECS = 2;
    const MSE_LIVE_EDGE_OFFSET_SECS = 0.5;

    // MSE over go2rtc's WebSocket API: go2rtc picks a track matching the
    // offered codecs, replies with its MIME type, then sends fMP4
    // segments for a SourceBuffer.
    class Go2rtcMseTransport {

        constructor( videoElement, sourceUrl, listener ) {
            this.video = videoElement;
            this.sourceUrl = sourceUrl;
            this.listener = listener;
            this.socket = null;
            this.mediaSource = null;
            this.sourceBuffer = null;
            this.objectUrl = null;
            this.pendingSegments = [];
            this.isClosed = false;
            this._handlePlaying = () => this._notify( 'onLive' );
            this._handleVideoError = () => this._reportVideoError();
        }

        open() {
            // ManagedMediaSource: iPadOS 17+, where MediaSource may be absent.
            const MediaSourceClass = window.ManagedMediaSource || window.MediaSource;
            const codecs = MediaSourceClass
                ? GO2RTC_CANDIDATE_CODECS.filter( ( codec ) =>
                    MediaSourceClass.isTypeSupported( `video/mp4; codecs="${codec}"` ))
                : [];
            if ( codecs.length === 0 ) {
                this._notify( 'onUnsupported' );
                return;
            }
            this.mediaSource = new MediaSourceClass();
            this.mediaSource.addEventListener(
                'sourceopen', () => this._openSocket( codecs ), { once: true } );
            this.video.addEventListener( 'playing', this._handlePlaying );
            this.video.addEventListener( 'error', this._handleVideoError );
            if ( MediaSourceClass === window.ManagedMediaSource ) {
                this.video.disableRemotePlayback = true;
                this.video.srcObject = this.mediaSource;
            } else {
                this.objectUrl = URL.createObjectURL( this.mediaSource );
                this.video.src = this.objectUrl;
            }
        }

        close() {
            this.isClosed = true;
            this.video.removeEventListener( 'playing', this._handlePlaying );
            this.video.removeEventListener( 'error', this._handleVideoError );
            if ( this.socket ) {
                this.socket.close();
                this.socket = null;
            }
            this.video.removeAttribute( 'src' );
            this.video.srcObject = null;
            this.video.load();  // Drops the MediaSource and shows the poster again.
            if ( this.objectUrl ) {
                URL.revokeObjectURL( this.objectUrl );
                this.objectUrl = null;
            }
            this.mediaSource = null;
            this.sourceBuffer = null;
            this.pendingSegments = [];
        }

        _openSocket( codecs ) {
            if ( this.isClosed ) return;
            this.socket = new WebSocket( this.sourceUrl );
            this.socket.binaryType = 'arraybuffer';
            this.socket.addEventListener( 'open', () => {
                this.socket.send( JSON.stringify({
                    type: Go2rtcWire.TYPE_MSE,
                    value: codecs.join( ',' ),
                }));
            });
            this.socket.addEventListener( 'message', ( event ) => this._handleMessage( event.data ));
            // A socket error is always followed by close.
            this.socket.addEventListener( 'close', () => this._notify( 'onFailure', 'Connection closed' ));
        }

        _handleMessage( data ) {
            if ( typeof data !== 'string' ) {
                this._queueSegment( data );
                return;
            }
            let message;
            try {
                message = JSON.parse( data );
            } catch ( e ) {
                return;
            }
            if ( message.type === Go2rtcWire.TYPE_MSE ) {
                this._createSourceBuffer( message.value );
            } else if ( message.type === Go2rtcWire.TYPE_ERROR ) {
                if ( String( message.value ).includes( Go2rtcWire.CODECS_NOT_MATCHED )) {
                    this._notify( 'onUnsupported' );
                } else {
                    this._notify( 'onFailure', message.value );
                }
            }
        }

        _createSourceBuffer( mimeType ) {
            try {
                this.sourceBuffer = this.mediaSource.addSourceBuffer( mimeType );
            } catch ( e ) {
                this._notify( 'onUnsupported' );
                return;
            }
            this.sourceBuffer.mode = 'segments';
            this.sourceBuffer.addEventListener( 'updateend', () => this._handleUpdateEnd() );
        }

        _queueSegment( segment ) {
            if ( ! this.sourceBuffer ) return;
            this.pendingSegments.push( segment );
            this._appendNextSegment();
        }

        _appendNextSegment() {
            if ( this.sourceBuffer.updating || this.pendingSegments.length === 0 ) return;
            try {
                this.sourceBuffer.appendBuffer( this.pendingSegments.shift() );
            } catch ( e ) {
                this._notify( 'onFailure', e.message );
            }
        }

        _handleUpdateEnd() {
            if ( this.isClosed ) return;
            this._keepNearLiveEdge();
            this._appendNextSegment();
            if ( this.video.paused ) {
                this.video.play().catch( () => {} );
            }
        }

        _keepNearLiveEdge() {
            const buffered = this.sourceBuffer.buffered;
            if ( buffered.length === 0 ) return;
            const liveEdge = buffered.end( buffered.length - 1 );
            if ( liveEdge - this.video.currentTime > MSE_MAX_LATENCY_SECS ) {
                this.video.currentTime = liveEdge - MSE_LIVE_EDGE_OFFSET_SECS;
            }
            // Trim only past twice the keep window: a removal stops at a
            // keyframe, so trimming at the exact boundary could repeat
            // on every update.
            const bufferStart = buffered.start( 0 );
            if ( this.video.currentTime - bufferStart > 2 * MSE_BUFFER_KEEP_SECS ) {
                try {
                    this.sourceBuffer.remove( bufferStart, this.video.currentTime - MSE_BUFFER_KEEP_SECS );
                } catch ( e ) {
                    this._notify( 'onFailure', e.message );
                }
            }
        }

        // A stream the decoder rejects outright can't play here. Other
        // media errors (e.g., a corrupt segment after a restart) may pass,
        // so they end this connection only.
        _reportVideoError() {
            const error = this.video.error;
            if ( error && error.code === MediaError.MEDIA_ERR_SRC_NOT_SUPPORTED ) {
                this._notify( 'onUnsupported' );
            } else {
                this._notify( 'onFailure', error ? error.message : 'Media error' );
            }
        }

        _notify( callbackName, argument ) {
            if ( this.isClosed ) return;
            this.listener[ callbackName ]( argument );
        }
    }

    /*
      PLAYER

      One per player element. Runs a transport only while the player is
      active (page visible and element in or near the viewport), and
      decides the displayed state:

      - A lost or stalled connection reconnects with backoff, showing
        RECONNECTING, or SNAPSHOT once it has been unreachable for a
        while (retries continue in the background).
      - A stream this browser can't decode, or any stream on a device
        declared without live video, shows SNAPSHOT and never connects.

      Snapshots come from the template's <img>, refreshed through
      Hi.snapshotStream. Without one, those cases show OFFLINE.
    */
    class LivePlayer {

        constructor( element, TransportClass, options = {} ) {
            this.element = element;
            this.TransportClass = TransportClass;
            this.video = element.querySelector( 'video' );
            this.snapshotImage = element.querySelector( `.${Hi.VIDEO_LIVE_SNAPSHOT_CLASS}` );
            this.snapshotStream = options.snapshotStream ?? window.Hi.snapshotStream;
            this.timing = Object.assign( {}, PlayerTiming, options.timing );
            this.isLiveVideoAvailable = options.isLiveVideoAvailable
                ?? window.Hi.device.isAvailable( LIVE_VIDEO_CAPABILITY );
            this.isPageVisible = options.isPageVisible ?? ! document.hidden;
            this.isInView = false;
            this.isActive = false;
            this.isUnsupported = false;
            this.transport = null;
            this.progressTimer = null;
            this.reconnectTimer = null;
            this.failureCount = 0;
            this.unreachableSinceMs = null;
            this.isSnapshotStreaming = false;
            // Always start suspended with no stale fallback reason, even when
            // constructed from markup that carries serialized attributes.
            this._setState( PlayerState.SUSPENDED );
            this.element.removeAttribute( Hi.VIDEO_FALLBACK_REASON_ATTR );
            this._handleTimeUpdate = () => {
                if ( this.transport ) this._restartProgressTimer();
            };
            this._handleSnapshotError = () => this._setState( PlayerState.OFFLINE );
            this._handleSnapshotLoad = () => this._setState( PlayerState.SNAPSHOT );
            this.video.addEventListener( 'timeupdate', this._handleTimeUpdate );
        }

        get state() {
            return this.element.getAttribute( Hi.VIDEO_PLAYER_STATE_ATTR );
        }

        setPageVisible( isPageVisible ) {
            this.isPageVisible = isPageVisible;
            this._updateActivity();
        }

        setInView( isInView ) {
            this.isInView = isInView;
            this._updateActivity();
        }

        destroy() {
            this._suspend();
            this.video.removeEventListener( 'timeupdate', this._handleTimeUpdate );
        }

        _updateActivity() {
            const shouldBeActive = this.isPageVisible && this.isInView;
            if ( shouldBeActive === this.isActive ) return;
            this.isActive = shouldBeActive;
            if ( shouldBeActive ) {
                this._activate();
            } else {
                this._suspend();
            }
        }

        _activate() {
            if ( ! this.isLiveVideoAvailable ) {
                this._showSnapshot( FallbackReason.DEVICE );
                return;
            }
            if ( this.isUnsupported ) {
                this._showSnapshot( FallbackReason.CODEC );
                return;
            }
            this._setState( PlayerState.CONNECTING );
            this._connect();
        }

        _suspend() {
            this._closeTransport();
            this._clearReconnectTimer();
            this._stopSnapshotStream();
            this.failureCount = 0;
            this.unreachableSinceMs = null;
            this._setState( PlayerState.SUSPENDED );
        }

        _connect() {
            this.transport = new this.TransportClass( this.video, this.element.getAttribute( Hi.VIDEO_SOURCE_URL_ATTR ), {
                onLive: () => this._handleLive(),
                onUnsupported: () => this._handleUnsupported(),
                onFailure: ( message ) => this._handleFailure( message ),
            });
            this._restartProgressTimer();
            this.transport.open();
        }

        _handleLive() {
            this.failureCount = 0;
            this.unreachableSinceMs = null;
            this._stopSnapshotStream();
            this.element.removeAttribute( Hi.VIDEO_FALLBACK_REASON_ATTR );
            this._restartProgressTimer();
            this._setState( PlayerState.LIVE );
        }

        _handleUnsupported() {
            this.isUnsupported = true;
            this._closeTransport();
            this._clearReconnectTimer();
            this._showSnapshot( FallbackReason.CODEC );
        }

        _handleFailure( message ) {
            console.warn( 'Live video failed:', this.element.getAttribute( Hi.VIDEO_SOURCE_URL_ATTR ), message );
            this._closeTransport();
            if ( this.unreachableSinceMs === null ) {
                this.unreachableSinceMs = Date.now();
            }
            const unreachableMs = Date.now() - this.unreachableSinceMs;
            if ( unreachableMs >= this.timing.SNAPSHOT_FALLBACK_AFTER_MS ) {
                if ( ! this.isSnapshotStreaming ) {
                    this._showSnapshot( FallbackReason.UNREACHABLE );
                }
            } else {
                this._setState( PlayerState.RECONNECTING );
            }
            this._scheduleReconnect();
        }

        _scheduleReconnect() {
            const delays = this.timing.RECONNECT_DELAYS_MS;
            const delayMs = delays[ Math.min( this.failureCount, delays.length - 1 ) ];
            this.failureCount += 1;
            this.reconnectTimer = setTimeout( () => {
                this.reconnectTimer = null;
                this._connect();
            }, delayMs );
        }

        _showSnapshot( reason ) {
            if ( ! this.snapshotImage ) {
                this._setState( PlayerState.OFFLINE );
                return;
            }
            this.element.setAttribute( Hi.VIDEO_FALLBACK_REASON_ATTR, reason );
            this._setState( PlayerState.SNAPSHOT );
            this._startSnapshotStream();
        }

        // A failed snapshot refresh shows the offline placeholder, and
        // the next good one brings the snapshot back.
        _startSnapshotStream() {
            if ( this.isSnapshotStreaming ) return;
            this.snapshotImage.addEventListener( 'error', this._handleSnapshotError );
            this.snapshotImage.addEventListener( 'load', this._handleSnapshotLoad );
            this.snapshotStream.start( this.snapshotImage );
            this.isSnapshotStreaming = true;
        }

        _stopSnapshotStream() {
            if ( ! this.isSnapshotStreaming ) return;
            this.snapshotImage.removeEventListener( 'error', this._handleSnapshotError );
            this.snapshotImage.removeEventListener( 'load', this._handleSnapshotLoad );
            this.snapshotStream.stop( this.snapshotImage );
            this.isSnapshotStreaming = false;
        }

        _restartProgressTimer() {
            this._clearProgressTimer();
            this.progressTimer = setTimeout(
                () => this._handleFailure( 'No video progress' ),
                this.timing.PROGRESS_TIMEOUT_MS );
        }

        _closeTransport() {
            this._clearProgressTimer();
            if ( this.transport ) {
                this.transport.close();
                this.transport = null;
            }
        }

        _clearProgressTimer() {
            if ( this.progressTimer !== null ) {
                clearTimeout( this.progressTimer );
                this.progressTimer = null;
            }
        }

        _clearReconnectTimer() {
            if ( this.reconnectTimer !== null ) {
                clearTimeout( this.reconnectTimer );
                this.reconnectTimer = null;
            }
        }

        _setState( state ) {
            this.element.setAttribute( Hi.VIDEO_PLAYER_STATE_ATTR, state );
        }
    }

    /*
      REGISTRY

      Owns player lifecycle: mounts players for player elements as
      content renders, destroys them before their elements are removed
      and when the page goes away, and tells them when the page is
      hidden or they scroll out of view. Never holds an element past its
      removal: async MAIN re-renders replace these subtrees.
    */
    const LivePlayerRegistry = {

        players: new Map(),          // element -> LivePlayer
        scrollRoots: new Map(),      // element -> its scroll root at mount (null: the viewport)
        inViewObservers: new Map(),  // scroll root -> { observer, elementCount }
        inViewStates: new Map(),     // element -> { inScrollRoot, inViewport }
        viewportObserver: null,

        // Keyed by the string form of VideoStreamType.
        transportsByStreamType: {
            'go2rtc': Go2rtcMseTransport,
        },

        mount: function( element ) {
            if ( this.players.has( element )) return;
            const TransportClass = this.transportsByStreamType[ element.getAttribute( Hi.VIDEO_STREAM_TYPE_ATTR ) ];
            if ( ! TransportClass ) {
                console.warn( 'No live video transport for stream type:',
                              element.getAttribute( Hi.VIDEO_STREAM_TYPE_ATTR ));
                element.setAttribute( Hi.VIDEO_PLAYER_STATE_ATTR, PlayerState.OFFLINE );
                return;
            }
            const player = new LivePlayer( element, TransportClass );
            this.players.set( element, player );
            // The observer reports each element's initial visibility,
            // which starts players that are in view.
            this._observeInView( element );
        },

        unmount: function( element ) {
            const player = this.players.get( element );
            if ( ! player ) return;
            this._unobserveInView( element );
            player.destroy();
            this.players.delete( element );
        },

        closeWithin: function( $scope ) {
            if ( ! $scope || ! $scope.find ) return;
            const registry = this;
            $scope.find( PLAYER_SELECTOR ).each( function() {
                registry.unmount( this );
            });
        },

        reconcile: function() {
            for ( const element of Array.from( this.players.keys() )) {
                if ( ! element.isConnected ) {
                    this.unmount( element );
                }
            }
            document.querySelectorAll( PLAYER_SELECTOR ).forEach(
                ( element ) => this.mount( element ) );
        },

        cleanup: function() {
            for ( const element of Array.from( this.players.keys() )) {
                this.unmount( element );
            }
        },

        setPageVisible: function( isPageVisible ) {
            this.players.forEach( ( player ) => player.setPageVisible( isPageVisible ));
        },

        // One observer per scroll root, disconnected once it observes
        // nothing (e.g., its modal closed). The root is recorded at mount,
        // since an element being unmounted may already be detached.
        //
        // An element that leaves its scroll root's containing block chain
        // while still on screen (native full screen in the top layer, or
        // position: fixed) never intersects that root. A margin-free
        // viewport observer covers that case; it still honors the scroll
        // root's clipping, so a player scrolled out of view stays out.
        _observeInView: function( element ) {
            const root = element.closest( SCROLL_ROOT_SELECTOR );
            let rootObserver = this.inViewObservers.get( root );
            if ( ! rootObserver ) {
                rootObserver = {
                    observer: new IntersectionObserver( ( entries ) => {
                        entries.forEach( ( entry ) => this._updateInView(
                            entry.target, { inScrollRoot: entry.isIntersecting }));
                    }, { root: root, rootMargin: IN_VIEW_ROOT_MARGIN }),
                    elementCount: 0,
                };
                this.inViewObservers.set( root, rootObserver );
            }
            rootObserver.observer.observe( element );
            rootObserver.elementCount += 1;
            this.scrollRoots.set( element, root );
            this.inViewStates.set( element, { inScrollRoot: false, inViewport: false });
            if ( root !== null ) {
                this._getViewportObserver().observe( element );
            }
        },

        _getViewportObserver: function() {
            if ( ! this.viewportObserver ) {
                this.viewportObserver = new IntersectionObserver( ( entries ) => {
                    entries.forEach( ( entry ) => this._updateInView(
                        entry.target, { inViewport: entry.isIntersecting }));
                });
            }
            return this.viewportObserver;
        },

        _updateInView: function( element, change ) {
            const state = this.inViewStates.get( element );
            const player = this.players.get( element );
            if ( ! state || ! player ) return;
            Object.assign( state, change );
            player.setInView( state.inScrollRoot || state.inViewport );
        },

        _unobserveInView: function( element ) {
            const root = this.scrollRoots.get( element );
            this.scrollRoots.delete( element );
            this.inViewStates.delete( element );
            if ( this.viewportObserver ) {
                this.viewportObserver.unobserve( element );
            }
            const rootObserver = this.inViewObservers.get( root );
            if ( ! rootObserver ) return;
            rootObserver.observer.unobserve( element );
            rootObserver.elementCount -= 1;
            if ( rootObserver.elementCount === 0 ) {
                rootObserver.observer.disconnect();
                this.inViewObservers.delete( root );
            }
        },
    };

    function registerHook( hookName, fn ) {
        if ( typeof window.AN === 'object'
             && typeof window.AN[ hookName ] === 'function' ) {
            window.AN[ hookName ]( fn );
        }
    }
    registerHook( 'addBeforeContentRemovalFunction',
                  ( $subtree ) => LivePlayerRegistry.closeWithin( $subtree ));
    registerHook( 'addAfterAsyncRenderFunction', () => LivePlayerRegistry.reconcile() );
    registerHook( 'addAfterModalRenderFunction', () => LivePlayerRegistry.reconcile() );

    document.addEventListener( 'visibilitychange',
                               () => LivePlayerRegistry.setPageVisible( ! document.hidden ));
    // On a full page navigation the browser closes the sockets during
    // teardown, and some browsers report those closes before pagehide:
    // players would log them as failures and schedule reconnects.
    // Closing on beforeunload comes first; pagehide still covers
    // browsers that skip beforeunload (iOS).
    window.addEventListener( 'beforeunload', () => LivePlayerRegistry.cleanup() );
    window.addEventListener( 'pagehide', () => LivePlayerRegistry.cleanup() );
    // A page restored from the back/forward cache comes back without
    // the players destroyed on leaving it.
    window.addEventListener( 'pageshow', ( event ) => {
        if ( event.persisted ) LivePlayerRegistry.reconcile();
    });

    if ( document.readyState === 'loading' ) {
        document.addEventListener( 'DOMContentLoaded', () => LivePlayerRegistry.reconcile() );
    } else {
        LivePlayerRegistry.reconcile();
    }

    window.Hi.liveVideo = {
        PlayerState: PlayerState,
        FallbackReason: FallbackReason,
        LivePlayer: LivePlayer,
        LivePlayerRegistry: LivePlayerRegistry,
    };

})();
