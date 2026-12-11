/**
 * Unit tests for video-live-player.js: the LivePlayer state machine
 * driven through a fake transport, and the registry's lifecycle.
 */

(function() {
    'use strict';

    const liveVideo = window.Hi.liveVideo;
    const PlayerState = liveVideo.PlayerState;
    const FallbackReason = liveVideo.FallbackReason;

    class FakeTransport {
        constructor( videoElement, sourceUrl, listener ) {
            this.sourceUrl = sourceUrl;
            this.listener = listener;
            this.isOpen = false;
            this.isClosed = false;
            FakeTransport.instances.push( this );
        }
        open() { this.isOpen = true; }
        close() { this.isClosed = true; }
    }
    FakeTransport.instances = [];

    function latestTransport() {
        return FakeTransport.instances[ FakeTransport.instances.length - 1 ];
    }

    function createFakeSnapshotStream() {
        return {
            started: [],
            stopped: [],
            start: function( element ) { this.started.push( element ); },
            stop: function( element ) { this.stopped.push( element ); },
        };
    }

    function createPlayerElement( options = {} ) {
        const element = document.createElement( 'div' );
        element.setAttribute( 'data-video-live', '' );
        element.dataset.streamType = options.streamType || 'go2rtc';
        element.dataset.sourceUrl = 'ws://frigate/live/mse/api/ws?src=front';
        element.dataset.state = PlayerState.SUSPENDED;
        element.appendChild( document.createElement( 'video' ));
        if ( options.hasSnapshot !== false ) {
            const image = document.createElement( 'img' );
            image.className = 'hi-live-player-snapshot';
            element.appendChild( image );
        }
        document.getElementById( 'qunit-fixture' ).appendChild( element );
        return element;
    }

    function after( ms ) {
        return new Promise( ( resolve ) => setTimeout( resolve, ms ));
    }

    QUnit.module( 'LivePlayer', function( hooks ) {
        let snapshotStream;
        let players;

        hooks.beforeEach( function() {
            FakeTransport.instances = [];
            snapshotStream = createFakeSnapshotStream();
            players = [];
        });

        hooks.afterEach( function() {
            players.forEach( ( player ) => player.destroy() );
        });

        // Active (visible, in view) unless told otherwise. Timings are long
        // unless a test shortens them.
        function createPlayer( element, timing = {}, options = {} ) {
            const player = new liveVideo.LivePlayer( element, FakeTransport, {
                snapshotStream: snapshotStream,
                isPageVisible: true,
                isLiveVideoAvailable: options.isLiveVideoAvailable ?? true,
                timing: Object.assign({
                    PROGRESS_TIMEOUT_MS: 60000,
                    RECONNECT_DELAYS_MS: [ 60000 ],
                    SNAPSHOT_FALLBACK_AFTER_MS: 60000,
                }, timing ),
            });
            players.push( player );
            return player;
        }

        function startPlayer( element, timing = {}, options = {} ) {
            const player = createPlayer( element, timing, options );
            player.setInView( true );
            return player;
        }

        QUnit.test( 'connects only once in view', function( assert ) {
            const element = createPlayerElement();
            const player = createPlayer( element );
            assert.strictEqual( FakeTransport.instances.length, 0 );
            player.setInView( true );
            assert.strictEqual( player.state, PlayerState.CONNECTING );
            assert.true( latestTransport().isOpen );
            assert.strictEqual( latestTransport().sourceUrl, element.dataset.sourceUrl );
        });

        QUnit.test( 'playing video goes live', function( assert ) {
            const player = startPlayer( createPlayerElement() );
            latestTransport().listener.onLive();
            assert.strictEqual( player.state, PlayerState.LIVE );
        });

        QUnit.test( 'undecodable stream shows snapshots for good', async function( assert ) {
            const element = createPlayerElement();
            const player = startPlayer( element, { RECONNECT_DELAYS_MS: [ 5 ] });
            const transport = latestTransport();
            transport.listener.onUnsupported();
            assert.strictEqual( player.state, PlayerState.SNAPSHOT );
            assert.strictEqual( element.dataset.fallbackReason, FallbackReason.CODEC );
            assert.true( transport.isClosed );
            assert.deepEqual( snapshotStream.started,
                              [ element.querySelector( '.hi-live-player-snapshot' ) ] );
            await after( 20 );
            assert.strictEqual( FakeTransport.instances.length, 1, 'no reconnect' );
        });

        QUnit.test( 'undecodable stream without a snapshot is offline', function( assert ) {
            const player = startPlayer( createPlayerElement({ hasSnapshot: false }));
            latestTransport().listener.onUnsupported();
            assert.strictEqual( player.state, PlayerState.OFFLINE );
            assert.deepEqual( snapshotStream.started, [] );
        });

        QUnit.test( 'failure reconnects after the backoff delay', async function( assert ) {
            const player = startPlayer( createPlayerElement(), { RECONNECT_DELAYS_MS: [ 5 ] });
            const firstTransport = latestTransport();
            firstTransport.listener.onLive();
            firstTransport.listener.onFailure( 'Connection closed' );
            assert.strictEqual( player.state, PlayerState.RECONNECTING );
            assert.true( firstTransport.isClosed );
            await after( 20 );
            assert.strictEqual( FakeTransport.instances.length, 2 );
            assert.true( latestTransport().isOpen );
            assert.strictEqual( player.state, PlayerState.RECONNECTING, 'until video plays' );
            latestTransport().listener.onLive();
            assert.strictEqual( player.state, PlayerState.LIVE );
        });

        QUnit.test( 'backoff grows per failure and resets once live', async function( assert ) {
            startPlayer( createPlayerElement(), { RECONNECT_DELAYS_MS: [ 5, 60 ] });
            latestTransport().listener.onFailure( 'down' );
            await after( 20 );
            assert.strictEqual( FakeTransport.instances.length, 2, 'first delay' );
            latestTransport().listener.onFailure( 'down' );
            await after( 20 );
            assert.strictEqual( FakeTransport.instances.length, 2, 'second delay is longer' );
            await after( 60 );
            assert.strictEqual( FakeTransport.instances.length, 3 );
            latestTransport().listener.onLive();
            latestTransport().listener.onFailure( 'down' );
            await after( 20 );
            assert.strictEqual( FakeTransport.instances.length, 4, 'back to the first delay' );
        });

        QUnit.test( 'unreachable long enough shows snapshots and keeps retrying', async function( assert ) {
            const element = createPlayerElement();
            const player = startPlayer( element, {
                RECONNECT_DELAYS_MS: [ 5 ],
                SNAPSHOT_FALLBACK_AFTER_MS: 0,
            });
            latestTransport().listener.onFailure( 'down' );
            assert.strictEqual( player.state, PlayerState.SNAPSHOT );
            assert.strictEqual( element.dataset.fallbackReason, FallbackReason.UNREACHABLE );
            assert.strictEqual( snapshotStream.started.length, 1 );
            await after( 20 );
            assert.strictEqual( FakeTransport.instances.length, 2, 'still retrying' );
            assert.strictEqual( player.state, PlayerState.SNAPSHOT, 'while retrying' );
            latestTransport().listener.onLive();
            assert.strictEqual( player.state, PlayerState.LIVE );
            assert.strictEqual( snapshotStream.stopped.length, 1 );
            assert.strictEqual( element.dataset.fallbackReason, undefined );
        });

        QUnit.test( 'no video progress counts as a failure', async function( assert ) {
            const player = startPlayer( createPlayerElement(), { PROGRESS_TIMEOUT_MS: 5 });
            const transport = latestTransport();
            await after( 20 );
            assert.strictEqual( player.state, PlayerState.RECONNECTING );
            assert.true( transport.isClosed );
        });

        QUnit.test( 'video progress keeps a live stream alive', async function( assert ) {
            const element = createPlayerElement();
            const player = startPlayer( element, { PROGRESS_TIMEOUT_MS: 30 });
            latestTransport().listener.onLive();
            await after( 20 );
            element.querySelector( 'video' ).dispatchEvent( new Event( 'timeupdate' ));
            await after( 20 );
            assert.strictEqual( player.state, PlayerState.LIVE );
        });

        QUnit.test( 'leaving view suspends and coming back reconnects', async function( assert ) {
            const player = startPlayer( createPlayerElement(), { RECONNECT_DELAYS_MS: [ 5 ] });
            const firstTransport = latestTransport();
            firstTransport.listener.onFailure( 'down' );
            player.setInView( false );
            assert.strictEqual( player.state, PlayerState.SUSPENDED );
            await after( 20 );
            assert.strictEqual( FakeTransport.instances.length, 1, 'pending reconnect cancelled' );
            player.setInView( true );
            assert.strictEqual( player.state, PlayerState.CONNECTING );
            assert.strictEqual( FakeTransport.instances.length, 2 );
        });

        QUnit.test( 'hidden page suspends and closes the transport', function( assert ) {
            const player = startPlayer( createPlayerElement() );
            const transport = latestTransport();
            transport.listener.onLive();
            player.setPageVisible( false );
            assert.strictEqual( player.state, PlayerState.SUSPENDED );
            assert.true( transport.isClosed );
        });

        QUnit.test( 'undecodable stream resumes as snapshots without connecting', function( assert ) {
            const player = startPlayer( createPlayerElement() );
            latestTransport().listener.onUnsupported();
            player.setInView( false );
            assert.strictEqual( snapshotStream.stopped.length, 1 );
            player.setInView( true );
            assert.strictEqual( player.state, PlayerState.SNAPSHOT );
            assert.strictEqual( FakeTransport.instances.length, 1 );
        });

        QUnit.test( 'device without live video shows snapshots and never connects', function( assert ) {
            const element = createPlayerElement();
            const player = startPlayer( element, {}, { isLiveVideoAvailable: false });
            assert.strictEqual( player.state, PlayerState.SNAPSHOT );
            assert.strictEqual( element.dataset.fallbackReason, FallbackReason.DEVICE );
            assert.strictEqual( FakeTransport.instances.length, 0 );
            player.setInView( false );
            assert.strictEqual( snapshotStream.stopped.length, 1, 'polling stops out of view' );
        });

        QUnit.test( 'snapshot refresh failure is offline until the next good one', function( assert ) {
            const element = createPlayerElement();
            const image = element.querySelector( '.hi-live-player-snapshot' );
            const player = startPlayer( element );
            latestTransport().listener.onUnsupported();
            image.dispatchEvent( new Event( 'error' ));
            assert.strictEqual( player.state, PlayerState.OFFLINE );
            image.dispatchEvent( new Event( 'load' ));
            assert.strictEqual( player.state, PlayerState.SNAPSHOT );
        });

        QUnit.test( 'destroy releases the transport, timers and snapshots', async function( assert ) {
            const element = createPlayerElement();
            const image = element.querySelector( '.hi-live-player-snapshot' );
            const player = startPlayer( element, {
                RECONNECT_DELAYS_MS: [ 5 ],
                SNAPSHOT_FALLBACK_AFTER_MS: 0,
            });
            latestTransport().listener.onFailure( 'down' );
            player.destroy();
            assert.deepEqual( snapshotStream.stopped, [ image ] );
            await after( 20 );
            assert.strictEqual( FakeTransport.instances.length, 1, 'no reconnect' );
            image.dispatchEvent( new Event( 'error' ));
            assert.strictEqual( player.state, PlayerState.SUSPENDED, 'no longer listening' );
        });
    });

    QUnit.module( 'Go2rtcMseTransport', function() {
        const GO2RTC_CODECS_NOT_MATCHED =
            'mse: streams: codecs not matched: video:H264 => video:H265';

        function createTransport() {
            const calls = [];
            const listener = {
                onLive: () => calls.push([ 'live' ]),
                onUnsupported: () => calls.push([ 'unsupported' ]),
                onFailure: ( message ) => calls.push([ 'failure', message ]),
            };
            const Transport = liveVideo.LivePlayerRegistry.transportsByStreamType[ 'go2rtc' ];
            const transport = new Transport( document.createElement( 'video' ), 'ws://frigate/x', listener );
            return { transport: transport, calls: calls };
        }

        function errorMessage( value ) {
            return JSON.stringify({ type: 'error', value: value });
        }

        QUnit.test( 'codec mismatch error is unsupported', function( assert ) {
            const { transport, calls } = createTransport();
            transport._handleMessage( errorMessage( GO2RTC_CODECS_NOT_MATCHED ));
            assert.deepEqual( calls, [[ 'unsupported' ]] );
        });

        QUnit.test( 'other errors are failures', function( assert ) {
            const { transport, calls } = createTransport();
            transport._handleMessage( errorMessage( 'mse: stream not found' ));
            assert.deepEqual( calls, [[ 'failure', 'mse: stream not found' ]] );
        });

        QUnit.test( 'unparseable text and early segments are ignored', function( assert ) {
            const { transport, calls } = createTransport();
            transport._handleMessage( 'not json' );
            transport._handleMessage( new ArrayBuffer( 8 ));
            assert.deepEqual( calls, [] );
        });

        QUnit.test( 'nothing is reported after close', function( assert ) {
            const { transport, calls } = createTransport();
            transport.close();
            transport._handleMessage( errorMessage( 'mse: stream not found' ));
            assert.deepEqual( calls, [] );
        });

        QUnit.test( 'a rejected source is unsupported, other media errors failures', function( assert ) {
            for ( const [ code, expected ] of [
                [ MediaError.MEDIA_ERR_SRC_NOT_SUPPORTED, 'unsupported' ],
                [ MediaError.MEDIA_ERR_DECODE, 'failure' ],
            ]) {
                const { transport, calls } = createTransport();
                transport.video = { error: { code: code, message: 'media' } };
                transport._reportVideoError();
                assert.strictEqual( calls[ 0 ][ 0 ], expected, `code ${code}` );
            }
        });
    });

    QUnit.module( 'LivePlayerRegistry', function( hooks ) {
        const registry = liveVideo.LivePlayerRegistry;

        hooks.beforeEach( function() {
            registry.transportsByStreamType[ 'test-fake' ] = FakeTransport;
        });

        hooks.afterEach( function() {
            registry.cleanup();
            delete registry.transportsByStreamType[ 'test-fake' ];
        });

        QUnit.test( 'unknown stream type is offline and not mounted', function( assert ) {
            const element = createPlayerElement({ streamType: 'unknown' });
            registry.mount( element );
            assert.strictEqual( element.dataset.state, PlayerState.OFFLINE );
            assert.false( registry.players.has( element ));
        });

        QUnit.test( 'closeWithin unmounts players before their content is removed', function( assert ) {
            const element = createPlayerElement({ streamType: 'test-fake' });
            registry.reconcile();
            assert.true( registry.players.has( element ));
            registry.closeWithin( $( '#qunit-fixture' ));
            assert.false( registry.players.has( element ));
            assert.strictEqual( registry.inViewObservers.size, 0, 'idle observer released' );
        });

        QUnit.test( 'player is in view if either its scroll root or the viewport sees it', function( assert ) {
            const element = createPlayerElement({ streamType: 'test-fake' });
            registry.mount( element );
            const player = registry.players.get( element );

            registry._updateInView( element, { inScrollRoot: true, inViewport: true });
            assert.true( player.isInView, 'visible in both' );

            // E.g. full screen: out of the scroll root, still on screen.
            registry._updateInView( element, { inScrollRoot: false });
            assert.true( player.isInView, 'viewport alone keeps it in view' );

            registry._updateInView( element, { inViewport: false });
            assert.false( player.isInView, 'out of both is out of view' );
        });

        QUnit.test( 'reconcile unmounts removed elements and mounts new ones', function( assert ) {
            const oldElement = createPlayerElement({ streamType: 'test-fake' });
            registry.reconcile();
            assert.true( registry.players.has( oldElement ));
            oldElement.remove();
            const newElement = createPlayerElement({ streamType: 'test-fake' });
            registry.reconcile();
            assert.false( registry.players.has( oldElement ));
            assert.true( registry.players.has( newElement ));
        });
    });

})();
