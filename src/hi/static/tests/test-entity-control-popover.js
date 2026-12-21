/**
 * Unit tests for entity-control-popover.js: placement beside the
 * tapped item, and when the popover closes.
 */

(function() {
    'use strict';

    const VIEWPORT = { width: 800, height: 600 };
    const POPOVER = { width: 250, height: 100 };

    function rect( left, top, width, height ) {
        return { left: left, top: top, width: width, height: height };
    }

    QUnit.module('entityControlPopover.computePosition', function() {

        QUnit.test('centers below the item when there is room', function(assert) {
            const position = Hi.entityControlPopover.computePosition(
                rect( 300, 100, 40, 40 ), POPOVER, VIEWPORT );
            assert.deepEqual( position, { left: 320 - 125, top: 120 + 20 + 8 });
        });

        QUnit.test('flips above the item near the bottom edge', function(assert) {
            const position = Hi.entityControlPopover.computePosition(
                rect( 300, 520, 40, 40 ), POPOVER, VIEWPORT );
            assert.strictEqual( position.top, 540 - 28 - 100 );
        });

        QUnit.test('stays within the left and right edges', function(assert) {
            const atLeft = Hi.entityControlPopover.computePosition(
                rect( 0, 100, 20, 20 ), POPOVER, VIEWPORT );
            const atRight = Hi.entityControlPopover.computePosition(
                rect( 790, 100, 20, 20 ), POPOVER, VIEWPORT );
            assert.strictEqual( atLeft.left, 4 );
            assert.strictEqual( atRight.left, 800 - 250 - 4 );
        });

        QUnit.test('stays clear of a large area', function(assert) {
            // Offset is capped, so a tall anchor doesn't push it off screen.
            const position = Hi.entityControlPopover.computePosition(
                rect( 100, 0, 300, 500 ), POPOVER, VIEWPORT );
            assert.strictEqual( position.top, 250 + 45 + 8 );
        });
    });

    QUnit.module('entityControlPopover show and close', function( hooks ) {

        function render( contentAttrs ) {
            document.getElementById( 'qunit-fixture' ).innerHTML = `
              <svg id="view" width="100" height="100" viewBox="0 0 100 100"><g id="hi-entity-1" data-type="svg-icon"><rect x="20" y="20" width="10" height="10"></rect></g></svg>
              <div id="outside">x</div>
              <div id="hi-entity-control-popover" hidden>
                <div class="hi-control-popover-content" data-item-html-id="hi-entity-1" ${contentAttrs || ''}>
                  <form><button id="inside" data-sending-label="Sending">Change to Off</button></form>
                  <button type="button" class="hi-control-popover-close">x</button>
                </div>
              </div>`;
            return document.getElementById( 'hi-entity-control-popover' );
        }

        function isShown( container ) {
            return ! container.hidden && container.querySelector( '.hi-control-popover-content' ) !== null;
        }

        hooks.afterEach( function() {
            Hi.entityControlPopover.close();
        });

        QUnit.test('shows new content beside its item', function(assert) {
            const container = render();
            Hi.entityControlPopover.show();
            assert.ok( isShown( container ));
            assert.ok( container.style.left && container.style.top, 'positioned' );
        });

        QUnit.test('closes content restored from an earlier copy of the page', function(assert) {
            const container = render( 'data-shown' );
            Hi.entityControlPopover.show();
            assert.notOk( isShown( container ));
        });

        QUnit.test('closes when its item is gone', function(assert) {
            const container = render();
            container.querySelector( '.hi-control-popover-content' )
                .setAttribute( 'data-item-html-id', 'hi-entity-404' );
            Hi.entityControlPopover.show();
            assert.notOk( isShown( container ));
        });

        QUnit.test('closes on a tap outside, not inside', function(assert) {
            const container = render();
            Hi.entityControlPopover.show();
            document.getElementById( 'inside' ).dispatchEvent(
                new PointerEvent( 'pointerdown', { bubbles: true }));
            assert.ok( isShown( container ), 'tap inside keeps it open' );
            document.getElementById( 'outside' ).dispatchEvent(
                new PointerEvent( 'pointerdown', { bubbles: true }));
            assert.notOk( isShown( container ), 'tap outside closes it' );
        });

        QUnit.test('closes with its close button', function(assert) {
            const container = render();
            Hi.entityControlPopover.show();
            container.querySelector( '.hi-control-popover-close' ).click();
            assert.notOk( isShown( container ));
        });

        QUnit.test('closes on Escape', function(assert) {
            const container = render();
            Hi.entityControlPopover.show();
            document.dispatchEvent( new KeyboardEvent( 'keydown', { key: 'Escape' }));
            assert.notOk( isShown( container ));
        });

        QUnit.test('stays open and follows its item on resize', function(assert) {
            const container = render();
            Hi.entityControlPopover.show();
            const placedLeft = container.style.left;
            container.style.left = '999px';
            window.dispatchEvent( new Event( 'resize' ));
            assert.ok( isShown( container ));
            assert.strictEqual( container.style.left, placedLeft, 'placed beside its item again' );
        });

        QUnit.test('follows its item when the view zooms or rotates', function(assert) {
            const done = assert.async();
            const container = render();
            Hi.entityControlPopover.show();
            const placedLeft = container.style.left;
            container.style.left = '999px';
            document.getElementById( 'view' ).setAttribute( 'viewBox', '0 0 50 50' );
            setTimeout( function() {
                assert.ok( isShown( container ));
                assert.strictEqual( container.style.left, placedLeft, 'placed beside its item again' );
                done();
            }, 0 );
        });

        QUnit.test('closes when the view moves its item out of sight', function(assert) {
            const done = assert.async();
            const container = render();
            Hi.entityControlPopover.show();
            document.getElementById( 'view' ).setAttribute( 'viewBox', '500 500 100 100' );
            setTimeout( function() {
                assert.notOk( isShown( container ));
                done();
            }, 0 );
        });

        QUnit.test('closes on content that is not a popover', function(assert) {
            const container = render();
            Hi.entityControlPopover.show();
            container.innerHTML = '<h1>Server Error</h1>';
            Hi.entityControlPopover.show();
            assert.ok( container.hidden );
            assert.strictEqual( container.innerHTML, '' );
        });

        QUnit.test('marks the action as sending until a response arrives', function(assert) {
            const container = render();
            Hi.entityControlPopover.show();
            const button = document.getElementById( 'inside' );
            container.querySelector( 'form' ).dispatchEvent(
                new Event( 'submit', { bubbles: true, cancelable: true }));
            assert.strictEqual( button.textContent, 'Sending' );
            assert.ok( button.disabled, 'cannot be sent twice' );

            // A request that ended without replacing the content (e.g.,
            // the server was unreachable) leaves the action available.
            $( document ).trigger( 'ajaxComplete' );
            assert.strictEqual( button.textContent, 'Change to Off' );
            assert.notOk( button.disabled );
        });

        QUnit.test('closes on its own when asked to', function(assert) {
            const done = assert.async();
            const container = render( 'data-close-after-ms="20"' );
            Hi.entityControlPopover.show();
            assert.ok( isShown( container ));
            setTimeout( function() {
                assert.notOk( isShown( container ));
                done();
            }, 60 );
        });
    });
})();
