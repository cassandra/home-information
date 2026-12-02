/**
 * Unit tests for video-live-player.js: the LivePlayer state machine
 * driven through a fake transport, and the registry's lifecycle.
 */

(function() {
    'use strict';

    const liveVideo = window.Hi.liveVideo;
    const PlayerState = liveVideo.PlayerState;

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
        element.appendChild( document.createElement( 'video' ));
        if ( options.hasSnapshot !== false ) {
            const image = document.createElement( 'img' );
            image.className = 'hi-live-player-snapshot';
            element.appendChild( image );
        }
        document.getElementById( 'qunit-fixture' ).appendChild( element );
        return element;
    }

    QUnit.module( 'LivePlayer', function( hooks ) {
        let snapshotStream;

        hooks.beforeEach( function() {
            FakeTransport.instances = [];
            snapshotStream = createFakeSnapshotStream();
        });

        function startPlayer( element, options = {} ) {
            const player = new liveVideo.LivePlayer( element, FakeTransport, {
                snapshotStream: snapshotStream,
                firstFrameTimeoutMs: options.firstFrameTimeoutMs ?? 60000,
            });
            player.start();
            return { player: player, transport: FakeTransport.instances[ 0 ] };
        }

        QUnit.test( 'start connects to the source URL', function( assert ) {
            const element = createPlayerElement();
            const { player, transport } = startPlayer( element );
            assert.strictEqual( player.state, PlayerState.CONNECTING );
            assert.true( transport.isOpen );
            assert.strictEqual( transport.sourceUrl, element.dataset.sourceUrl );
            player.destroy();
        });

        QUnit.test( 'playing video goes live', function( assert ) {
            const { player, transport } = startPlayer( createPlayerElement() );
            transport.listener.onLive();
            assert.strictEqual( player.state, PlayerState.LIVE );
            player.destroy();
        });

        QUnit.test( 'undecodable stream falls back to snapshots with the codec reason', function( assert ) {
            const element = createPlayerElement();
            const { player, transport } = startPlayer( element );
            transport.listener.onUnsupported();
            assert.strictEqual( player.state, PlayerState.SNAPSHOT );
            assert.strictEqual( element.dataset.fallbackReason, liveVideo.FallbackReason.CODEC );
            assert.true( transport.isClosed );
            assert.deepEqual( snapshotStream.started,
                              [ element.querySelector( '.hi-live-player-snapshot' ) ] );
            player.destroy();
        });

        QUnit.test( 'undecodable stream without a snapshot is offline', function( assert ) {
            const { player, transport } = startPlayer( createPlayerElement({ hasSnapshot: false }));
            transport.listener.onUnsupported();
            assert.strictEqual( player.state, PlayerState.OFFLINE );
            assert.deepEqual( snapshotStream.started, [] );
            player.destroy();
        });

        QUnit.test( 'failure is offline and closes the transport', function( assert ) {
            const { player, transport } = startPlayer( createPlayerElement() );
            transport.listener.onLive();
            transport.listener.onFailure( 'Connection closed' );
            assert.strictEqual( player.state, PlayerState.OFFLINE );
            assert.true( transport.isClosed );
            player.destroy();
        });

        QUnit.test( 'no first frame in time is offline', function( assert ) {
            const done = assert.async();
            const { player, transport } = startPlayer( createPlayerElement(), { firstFrameTimeoutMs: 5 });
            setTimeout( function() {
                assert.strictEqual( player.state, PlayerState.OFFLINE );
                assert.true( transport.isClosed );
                player.destroy();
                done();
            }, 30 );
        });

        QUnit.test( 'going live cancels the first-frame timeout', function( assert ) {
            const done = assert.async();
            const { player, transport } = startPlayer( createPlayerElement(), { firstFrameTimeoutMs: 5 });
            transport.listener.onLive();
            setTimeout( function() {
                assert.strictEqual( player.state, PlayerState.LIVE );
                player.destroy();
                done();
            }, 30 );
        });

        QUnit.test( 'snapshot refresh failure is offline until the next good one', function( assert ) {
            const element = createPlayerElement();
            const image = element.querySelector( '.hi-live-player-snapshot' );
            const { player, transport } = startPlayer( element );
            transport.listener.onUnsupported();
            image.dispatchEvent( new Event( 'error' ));
            assert.strictEqual( player.state, PlayerState.OFFLINE );
            image.dispatchEvent( new Event( 'load' ));
            assert.strictEqual( player.state, PlayerState.SNAPSHOT );
            player.destroy();
        });

        QUnit.test( 'destroy closes the transport and stops snapshots', function( assert ) {
            const element = createPlayerElement();
            const image = element.querySelector( '.hi-live-player-snapshot' );
            const { player, transport } = startPlayer( element );
            transport.listener.onUnsupported();
            player.destroy();
            assert.true( transport.isClosed );
            assert.deepEqual( snapshotStream.stopped, [ image ] );
            image.dispatchEvent( new Event( 'error' ));
            assert.strictEqual( player.state, PlayerState.SNAPSHOT, 'no longer listening' );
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
