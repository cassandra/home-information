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

    const PLAYER_SELECTOR = '[data-video-live]';

    const PlayerState = {
        CONNECTING : 'connecting',
        LIVE       : 'live',
        SNAPSHOT   : 'snapshot',
        OFFLINE    : 'offline',
    };

    // Why a player shows snapshots instead of live video. Each value has
    // a matching ``data-for-reason`` message in the template.
    const FallbackReason = {
        CODEC : 'codec',
    };

    const FIRST_FRAME_TIMEOUT_MS = 10000;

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
                this.sourceBuffer.remove( bufferStart, this.video.currentTime - MSE_BUFFER_KEEP_SECS );
            }
        }

        _notify( callbackName, argument ) {
            if ( this.isClosed ) return;
            this.listener[ callbackName ]( argument );
        }
    }

    /*
      PLAYER

      One per player element. Runs the transport and decides the
      displayed state. Falls back to the snapshot <img>, refreshed by
      Hi.snapshotStream, when the stream can't be decoded here.
    */
    class LivePlayer {

        constructor( element, TransportClass, options = {} ) {
            this.element = element;
            this.TransportClass = TransportClass;
            this.video = element.querySelector( 'video' );
            this.snapshotImage = element.querySelector( '.hi-live-player-snapshot' );
            this.firstFrameTimeoutMs = options.firstFrameTimeoutMs ?? FIRST_FRAME_TIMEOUT_MS;
            this.snapshotStream = options.snapshotStream ?? window.Hi.snapshotStream;
            this.transport = null;
            this.firstFrameTimer = null;
            this.isSnapshotStreaming = false;
            this._handleSnapshotError = () => this._handleSnapshotResult( false );
            this._handleSnapshotLoad = () => this._handleSnapshotResult( true );
        }

        get state() {
            return this.element.dataset.state;
        }

        start() {
            this._setState( PlayerState.CONNECTING );
            this.transport = new this.TransportClass( this.video, this.element.dataset.sourceUrl, {
                onLive: () => this._handleLive(),
                onUnsupported: () => this._handleUnsupported(),
                onFailure: ( message ) => this._handleFailure( message ),
            });
            this.firstFrameTimer = setTimeout(
                () => this._handleFailure( 'No video received' ), this.firstFrameTimeoutMs );
            this.transport.open();
        }

        destroy() {
            this._closeTransport();
            this._stopSnapshotStream();
        }

        _handleLive() {
            this._clearFirstFrameTimer();
            this._setState( PlayerState.LIVE );
        }

        _handleUnsupported() {
            this._closeTransport();
            this._showSnapshot( FallbackReason.CODEC );
        }

        _handleFailure( message ) {
            console.warn( 'Live video failed:', this.element.dataset.sourceUrl, message );
            this._closeTransport();
            this._setState( PlayerState.OFFLINE );
        }

        _showSnapshot( reason ) {
            if ( ! this.snapshotImage ) {
                this._setState( PlayerState.OFFLINE );
                return;
            }
            this.element.dataset.fallbackReason = reason;
            this._setState( PlayerState.SNAPSHOT );
            this._startSnapshotStream();
        }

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

        // A failed snapshot refresh shows the offline placeholder, and
        // the next good one brings the snapshot back.
        _handleSnapshotResult( isLoaded ) {
            this._setState( isLoaded ? PlayerState.SNAPSHOT : PlayerState.OFFLINE );
        }

        _closeTransport() {
            this._clearFirstFrameTimer();
            if ( this.transport ) {
                this.transport.close();
                this.transport = null;
            }
        }

        _clearFirstFrameTimer() {
            if ( this.firstFrameTimer !== null ) {
                clearTimeout( this.firstFrameTimer );
                this.firstFrameTimer = null;
            }
        }

        _setState( state ) {
            this.element.dataset.state = state;
        }
    }

    /*
      REGISTRY

      Owns player lifecycle: mounts players for player elements as
      content renders, and destroys them before their elements are
      removed and when the page goes away. Never holds an element past
      its removal: async MAIN re-renders replace these subtrees.
    */
    const LivePlayerRegistry = {

        players: new Map(),  // element -> LivePlayer

        // Keyed by the string form of VideoStreamType.
        transportsByStreamType: {
            'go2rtc': Go2rtcMseTransport,
        },

        mount: function( element ) {
            if ( this.players.has( element )) return;
            const TransportClass = this.transportsByStreamType[ element.dataset.streamType ];
            if ( ! TransportClass ) {
                console.warn( 'No live video transport for stream type:', element.dataset.streamType );
                element.dataset.state = PlayerState.OFFLINE;
                return;
            }
            const player = new LivePlayer( element, TransportClass );
            this.players.set( element, player );
            player.start();
        },

        unmount: function( element ) {
            const player = this.players.get( element );
            if ( ! player ) return;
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

    window.addEventListener( 'pagehide', () => LivePlayerRegistry.cleanup() );
    // A page restored from the back/forward cache comes back without
    // the players that pagehide destroyed.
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
