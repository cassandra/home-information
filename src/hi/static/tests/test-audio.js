/**
 * Unit Tests for audio.js audible signals
 *
 * Signal <audio> elements loop, so a signal stops only when the module
 * pauses it. These tests check that stopping does not depend on when,
 * or whether, an element's play() promise settles.
 */

(function() {
    'use strict';

    const SIGNAL_DURATION_MS = 5 * 1000;

    QUnit.module('Hi.audio signals', function(hooks) {
        let originalSetTimeout;
        let originalClearTimeout;
        let originalIsAudioEnabled;
        let pendingTimers;
        let nextTimerId;

        hooks.beforeEach(function() {
            originalSetTimeout = window.setTimeout;
            originalClearTimeout = window.clearTimeout;
            originalIsAudioEnabled = Hi.settings.isAudioEnabled;

            pendingTimers = new Map();
            nextTimerId = 1;
            window.setTimeout = function( callback, delay ) {
                const timerId = nextTimerId++;
                pendingTimers.set( timerId, { callback, delay } );
                return timerId;
            };
            window.clearTimeout = function( timerId ) {
                pendingTimers.delete( timerId );
            };
            Hi.settings.isAudioEnabled = function() { return true; };
        });

        hooks.afterEach(function() {
            Hi.audio.clearAudibleSignal();
            window.setTimeout = originalSetTimeout;
            window.clearTimeout = originalClearTimeout;
            Hi.settings.isAudioEnabled = originalIsAudioEnabled;
        });

        // A real <audio> element whose playback is under test control:
        // play() returns a promise the test settles, and paused reflects
        // the module's calls.
        function addSignalElement( signalName ) {
            const elem = document.createElement( 'audio' );
            elem.id = `hi-audio-signal-${signalName}`;
            Object.defineProperty( elem, 'readyState', { value: 4 } );

            const control = { isPaused: true, resolvePlay: null, rejectPlay: null };
            elem.play = function() {
                control.isPaused = false;
                return new Promise( function( resolve, reject ) {
                    control.resolvePlay = resolve;
                    control.rejectPlay = reject;
                });
            };
            elem.pause = function() {
                control.isPaused = true;
            };
            document.getElementById( 'qunit-fixture' ).appendChild( elem );
            return control;
        }

        function signalEndTimers() {
            return Array.from( pendingTimers.values() )
                .filter( timer => timer.delay === SIGNAL_DURATION_MS );
        }

        function fireSignalEndTimers() {
            signalEndTimers().forEach( timer => timer.callback() );
        }

        function flushPromises() {
            return new Promise( resolve => originalSetTimeout( resolve, 0 ) );
        }

        QUnit.test('starting a signal stops one whose play is still pending', async function(assert) {
            const info = addSignalElement( 'TestInfo' );
            const alert = addSignalElement( 'TestAlert' );

            Hi.audio.startAudibleSignal( 'TestInfo' );
            Hi.audio.startAudibleSignal( 'TestAlert' );

            assert.ok( info.isPaused, 'Earlier signal paused before its play() settled' );
            assert.notOk( alert.isPaused, 'Later signal is playing' );

            info.resolvePlay();
            alert.resolvePlay();
            await flushPromises();
            fireSignalEndTimers();

            assert.ok( info.isPaused, 'Earlier signal still paused after both plays settle' );
            assert.ok( alert.isPaused, 'Later signal paused when its duration ends' );
        });

        QUnit.test('clearing during a pending play stops the signal', function(assert) {
            const alert = addSignalElement( 'TestAlert' );

            Hi.audio.startAudibleSignal( 'TestAlert' );
            Hi.audio.clearAudibleSignal();

            assert.ok( alert.isPaused, 'Signal paused although play() had not settled' );
            assert.equal( signalEndTimers().length, 0, 'No signal end timer left pending' );
        });

        QUnit.test('a play that never settles still ends after the signal duration', function(assert) {
            const alert = addSignalElement( 'TestAlert' );

            Hi.audio.startAudibleSignal( 'TestAlert' );

            assert.equal( signalEndTimers().length, 1, 'End timer scheduled when play() is called' );
            fireSignalEndTimers();
            assert.ok( alert.isPaused, 'Signal paused by the end timer' );
        });

        QUnit.test('an interrupted play is not reported as an error', async function(assert) {
            const info = addSignalElement( 'TestInfo' );
            addSignalElement( 'TestAlert' );
            const originalConsoleError = console.error;
            const errors = [];
            console.error = function( message ) { errors.push( message ); };
            try {
                Hi.audio.startAudibleSignal( 'TestInfo' );
                Hi.audio.startAudibleSignal( 'TestAlert' );
                info.rejectPlay( new DOMException( 'Interrupted by pause()', 'AbortError' ) );
                await flushPromises();
            } finally {
                console.error = originalConsoleError;
            }
            assert.deepEqual( errors, [], 'AbortError from a superseded play is not logged as an error' );
        });
    });
})();
