/**
 * Unit tests for video-fullscreen.js: native Fullscreen API vs CSS
 * viewport-fill fallback selection, external fullscreenchange syncing,
 * Escape exit, and cleanup on async DOM swaps / detachment.
 */

(function() {
    'use strict';

    const videoFullscreen = window.Hi.videoFullscreen;
    const MODE = videoFullscreen.MODE;
    const VideoFullscreenController = videoFullscreen.VideoFullscreenController;

    function createFakeDoc( options = {} ) {
        const rootElement = document.createElement( 'div' );
        const fixture = document.getElementById( 'qunit-fixture' );
        const doc = {
            fullscreenEnabled: options.fullscreenEnabled !== undefined
                ? options.fullscreenEnabled
                : true,
            fullscreenElement: null,
            documentElement: rootElement,
            body: fixture,
            exitCalls: 0,
            exitFullscreen: function() {
                doc.exitCalls += 1;
                doc.fullscreenElement = null;
                return Promise.resolve();
            },
            querySelector: function( selector ) {
                return fixture.querySelector( selector );
            },
            querySelectorAll: function( selector ) {
                return fixture.querySelectorAll( selector );
            },
        };
        return doc;
    }

    function createVideoContainer( options = {} ) {
        const container = document.createElement( 'div' );
        container.className = 'video-container';
        container.setAttribute( 'data-video-fullscreen', MODE.OFF );

        const button = document.createElement( 'button' );
        button.type = 'button';
        button.className = 'hi-video-fullscreen-toggle';
        button.setAttribute( 'data-video-fullscreen-toggle', '' );
        button.setAttribute( 'aria-pressed', 'false' );
        button.setAttribute( 'aria-label', 'Enter full screen' );
        button.setAttribute( 'title', 'Enter full screen' );
        container.appendChild( button );

        if ( options.requestFullscreen ) {
            container.requestFullscreen = options.requestFullscreen;
        }
        const parent = options.parent || document.getElementById( 'qunit-fixture' );
        parent.appendChild( container );
        return { container, button };
    }

    QUnit.module( 'Hi.videoFullscreen', function() {

        QUnit.test( 'uses native Fullscreen API when supported and syncs on external exit', async function( assert ) {
            const fakeDoc = createFakeDoc({ fullscreenEnabled: true });
            const controller = new VideoFullscreenController({
                document: fakeDoc,
                rootElement: fakeDoc.documentElement,
            });
            let requestCalls = 0;
            const { container, button } = createVideoContainer({
                requestFullscreen: function() {
                    requestCalls += 1;
                    fakeDoc.fullscreenElement = container;
                    controller.handleFullscreenChange();
                    return Promise.resolve();
                },
            });

            await controller.toggle( container );
            assert.strictEqual( requestCalls, 1, 'calls requestFullscreen on container' );
            assert.strictEqual( container.getAttribute( 'data-video-fullscreen' ), MODE.NATIVE );
            assert.strictEqual( button.getAttribute( 'aria-pressed' ), 'true' );
            assert.strictEqual( button.getAttribute( 'aria-label' ), 'Exit full screen' );
            assert.false(
                fakeDoc.documentElement.classList.contains( 'hi-video-fullscreen-open' ),
                'does not add CSS fallback root class in native mode'
            );

            // Simulate Esc / system gesture exiting native full screen.
            fakeDoc.fullscreenElement = null;
            controller.handleFullscreenChange();
            assert.strictEqual( container.getAttribute( 'data-video-fullscreen' ), MODE.OFF );
            assert.strictEqual( button.getAttribute( 'aria-pressed' ), 'false' );
            assert.strictEqual( button.getAttribute( 'aria-label' ), 'Enter full screen' );
        });

        QUnit.test( 'clears tracked state when an unmanaged inner element enters fullscreen', async function( assert ) {
            const fakeDoc = createFakeDoc({ fullscreenEnabled: true });
            const controller = new VideoFullscreenController({
                document: fakeDoc,
                rootElement: fakeDoc.documentElement,
            });
            const { container } = createVideoContainer({
                requestFullscreen: function() {
                    fakeDoc.fullscreenElement = container;
                    controller.handleFullscreenChange();
                    return Promise.resolve();
                },
            });
            const innerVideo = document.createElement( 'video' );
            container.appendChild( innerVideo );

            await controller.toggle( container );
            assert.strictEqual( container.getAttribute( 'data-video-fullscreen' ), MODE.NATIVE );

            // E.g. user clicked MP4 <video controls> native fullscreen button instead.
            fakeDoc.fullscreenElement = innerVideo;
            controller.handleFullscreenChange();
            assert.strictEqual( container.getAttribute( 'data-video-fullscreen' ), MODE.OFF );
            assert.strictEqual( controller.activeContainer, null );
        });

        QUnit.test( 'falls back to CSS viewport fill when native fullscreen is unsupported', async function( assert ) {
            const fakeDoc = createFakeDoc({ fullscreenEnabled: false });
            const controller = new VideoFullscreenController({
                document: fakeDoc,
                rootElement: fakeDoc.documentElement,
            });
            const { container, button } = createVideoContainer();

            await controller.toggle( container );
            assert.strictEqual( container.getAttribute( 'data-video-fullscreen' ), MODE.FALLBACK );
            assert.true(
                fakeDoc.documentElement.classList.contains( 'hi-video-fullscreen-open' ),
                'sets scroll-lock class on root in CSS fallback mode'
            );
            assert.strictEqual( button.getAttribute( 'aria-pressed' ), 'true' );

            // Pressing the toggle button again exits CSS fallback.
            await controller.toggle( container );
            assert.strictEqual( container.getAttribute( 'data-video-fullscreen' ), MODE.OFF );
            assert.false(
                fakeDoc.documentElement.classList.contains( 'hi-video-fullscreen-open' )
            );
            assert.strictEqual( button.getAttribute( 'aria-pressed' ), 'false' );
        });

        QUnit.test( 'falls back to CSS viewport fill when requestFullscreen rejects', async function( assert ) {
            const fakeDoc = createFakeDoc({ fullscreenEnabled: true });
            const controller = new VideoFullscreenController({
                document: fakeDoc,
                rootElement: fakeDoc.documentElement,
            });
            const { container } = createVideoContainer({
                requestFullscreen: function() {
                    return Promise.reject( new Error( 'Blocked by policy' ));
                },
            });

            await controller.toggle( container );
            assert.strictEqual( container.getAttribute( 'data-video-fullscreen' ), MODE.FALLBACK );
            assert.true( fakeDoc.documentElement.classList.contains( 'hi-video-fullscreen-open' ));
        });

        QUnit.test( 'Escape exits CSS fallback mode cleanly', async function( assert ) {
            const fakeDoc = createFakeDoc({ fullscreenEnabled: false });
            const controller = new VideoFullscreenController({
                document: fakeDoc,
                rootElement: fakeDoc.documentElement,
            });
            const { container, button } = createVideoContainer();

            await controller.toggle( container );
            assert.strictEqual( container.getAttribute( 'data-video-fullscreen' ), MODE.FALLBACK );

            let prevented = false;
            controller.handleKeydown({
                key: 'Escape',
                preventDefault: function() { prevented = true; },
            });
            assert.true( prevented, 'prevents default Escape handling while fallback is active' );
            assert.strictEqual( container.getAttribute( 'data-video-fullscreen' ), MODE.OFF );
            assert.false( fakeDoc.documentElement.classList.contains( 'hi-video-fullscreen-open' ));
            assert.strictEqual( button.getAttribute( 'aria-pressed' ), 'false' );
        });

        QUnit.test( 'delegated click resolves container from button or nested icon element', async function( assert ) {
            const fakeDoc = createFakeDoc({ fullscreenEnabled: false });
            const controller = new VideoFullscreenController({
                document: fakeDoc,
                rootElement: fakeDoc.documentElement,
            });
            const { container, button } = createVideoContainer();
            const iconSpan = document.createElement( 'span' );
            button.appendChild( iconSpan );

            let prevented = false;
            let stopped = false;
            controller.handleClick({
                target: iconSpan,
                preventDefault: function() { prevented = true; },
                stopPropagation: function() { stopped = true; },
            });
            assert.true( prevented );
            assert.true( stopped );
            assert.strictEqual( container.getAttribute( 'data-video-fullscreen' ), MODE.FALLBACK );
        });

        QUnit.test( 'closeWithin clears CSS fallback when swapped subtree contains container, and ignores unrelated swaps', async function( assert ) {
            const fakeDoc = createFakeDoc({ fullscreenEnabled: false });
            const controller = new VideoFullscreenController({
                document: fakeDoc,
                rootElement: fakeDoc.documentElement,
            });
            const fixture = document.getElementById( 'qunit-fixture' );
            const mainScope = document.createElement( 'div' );
            const otherScope = document.createElement( 'div' );
            fixture.appendChild( mainScope );
            fixture.appendChild( otherScope );

            const { container } = createVideoContainer({ parent: mainScope });
            await controller.toggle( container );
            assert.strictEqual( container.getAttribute( 'data-video-fullscreen' ), MODE.FALLBACK );

            // An unrelated fragment swap (e.g., alert banner) does not close fullscreen.
            controller.closeWithin( otherScope );
            assert.strictEqual( container.getAttribute( 'data-video-fullscreen' ), MODE.FALLBACK );
            assert.true( fakeDoc.documentElement.classList.contains( 'hi-video-fullscreen-open' ));

            // Main content swap cleans up before removal.
            controller.closeWithin( mainScope );
            assert.strictEqual( container.getAttribute( 'data-video-fullscreen' ), MODE.OFF );
            assert.false( fakeDoc.documentElement.classList.contains( 'hi-video-fullscreen-open' ));
        });

        QUnit.test( 'reconcile clears orphaned state after unexpected DOM detachment', async function( assert ) {
            const fakeDoc = createFakeDoc({ fullscreenEnabled: false });
            const controller = new VideoFullscreenController({
                document: fakeDoc,
                rootElement: fakeDoc.documentElement,
            });
            const { container } = createVideoContainer();
            await controller.toggle( container );
            assert.true( fakeDoc.documentElement.classList.contains( 'hi-video-fullscreen-open' ));

            container.remove();
            controller.reconcile();
            assert.strictEqual( controller.activeContainer, null );
            assert.strictEqual( controller.activeMode, null );
            assert.false( fakeDoc.documentElement.classList.contains( 'hi-video-fullscreen-open' ));
        });

        QUnit.test( 'Escape leaves CSS fallback active when a Bootstrap modal is open above it', async function( assert ) {
            const fakeDoc = createFakeDoc({ fullscreenEnabled: false });
            const controller = new VideoFullscreenController({
                document: fakeDoc,
                rootElement: fakeDoc.documentElement,
            });
            const { container } = createVideoContainer();
            const modal = document.createElement( 'div' );
            modal.className = 'modal show';
            document.getElementById( 'qunit-fixture' ).appendChild( modal );

            await controller.toggle( container );
            assert.strictEqual( container.getAttribute( 'data-video-fullscreen' ), MODE.FALLBACK );

            let prevented = false;
            controller.handleKeydown({
                key: 'Escape',
                preventDefault: function() { prevented = true; },
            });
            assert.false( prevented );
            assert.strictEqual( container.getAttribute( 'data-video-fullscreen' ), MODE.FALLBACK );
        });

        QUnit.test( 'direct DOM replacement outside antinode clears CSS fallback via observer', async function( assert ) {
            const fakeDoc = createFakeDoc({ fullscreenEnabled: false });
            const controller = new VideoFullscreenController({
                document: fakeDoc,
                rootElement: fakeDoc.documentElement,
            });
            const wrapper = document.createElement( 'div' );
            document.getElementById( 'qunit-fixture' ).appendChild( wrapper );
            createVideoContainer({ parent: wrapper });

            await controller.toggle( wrapper.firstElementChild );
            assert.true( fakeDoc.documentElement.classList.contains( 'hi-video-fullscreen-open' ));

            // Simulates auto-view revert replacing main content directly with .html().
            wrapper.innerHTML = '<div>Reverted</div>';
            await new Promise( ( resolve ) => setTimeout( resolve, 20 ));
            assert.strictEqual( controller.activeContainer, null );
            assert.strictEqual( controller.activeMode, null );
            assert.false( fakeDoc.documentElement.classList.contains( 'hi-video-fullscreen-open' ));
        });
    });

})();
