/**
 * Unit tests for 2-to-1 pointer transitions after pinch in
 * svg-entity-event-listeners.js and svg-bg-event-listeners.js.
 */

(function() {
    'use strict';

    function createPointerEvent( options ) {
        return {
            pointerId: options.pointerId,
            pointerType: options.pointerType || 'touch',
            buttons: options.buttons !== undefined ? options.buttons : 1,
            clientX: options.clientX,
            clientY: options.clientY,
            button: 0,
            target: options.target,
            preventDefault: function() {},
            stopImmediatePropagation: function() {},
        };
    }

    function createPointerTarget( id ) {
        const element = document.createElement( 'div' );
        element.id = id;
        element.setPointerCapture = function() {};
        element.releasePointerCapture = function() {};
        document.getElementById( 'qunit-fixture' ).appendChild( element );
        return element;
    }

    function createNoopCore( overrides = {} ) {
        return Object.assign({
            handlePointerGestureStart: function() {},
            handleSinglePointerEventStart: function() { return false; },
            handleSinglePointerEventMove: function() { return false; },
            handleSinglePointerEventEnd: function() { return false; },
            handleDoublePointerEventStart: function() { return false; },
            handleDoublePointerEventMove: function() { return false; },
            handleDoublePointerEventEnd: function() { return false; },
            handleLastPointerLocation: function() {},
        }, overrides );
    }

    function runPinchTransitionSuite( listeners, installMocks ) {

        QUnit.test( '2->1 pointerup starts single-pointer gesture from remaining finger event and position', function( assert ) {
            let startedSingleEvent = null;
            let lastPointerPosition = null;
            let sawDoubleMove = false;
            const restore = installMocks({
                onDoubleMove: function( doublePointerEvent ) {
                    sawDoubleMove = ( doublePointerEvent.deltaDistancePrevious > 0 );
                    return true;
                },
                onSingleStart: function( singlePointerEvent ) {
                    startedSingleEvent = singlePointerEvent;
                    return true;
                },
                onLastLocation: function( x, y ) {
                    lastPointerPosition = { x: x, y: y };
                },
            });

            try {
                const targetA = createPointerTarget( 'target-a' );
                const targetB = createPointerTarget( 'target-b' );
                const nowValues = [ 1000, 1020, 1040 ];
                const originalNow = Date.now;
                let nowIndex = 0;
                Date.now = function() {
                    const value = nowValues[ Math.min( nowIndex, nowValues.length - 1 ) ];
                    nowIndex += 1;
                    return value;
                };

                try {
                    listeners.handlePointerDownEvent( createPointerEvent({
                        pointerId: 1,
                        clientX: 40,
                        clientY: 60,
                        target: targetA,
                    }));
                    listeners.handlePointerDownEvent( createPointerEvent({
                        pointerId: 2,
                        clientX: 240,
                        clientY: 260,
                        target: targetB,
                    }));
                    listeners.handlePointerMoveEvent( createPointerEvent({
                        pointerId: 2,
                        clientX: 280,
                        clientY: 310,
                        target: targetB,
                    }));
                    assert.true( sawDoubleMove, 'two-finger pinch still measures distance delta with event stored' );

                    startedSingleEvent = null;
                    listeners.handlePointerUpEvent( createPointerEvent({
                        pointerId: 1,
                        clientX: 40,
                        clientY: 60,
                        target: targetA,
                    }));

                    assert.ok( startedSingleEvent, 'single-pointer gesture started on 2->1 transition' );
                    assert.strictEqual( startedSingleEvent.start.x, 280, 'starts at remaining finger X' );
                    assert.strictEqual( startedSingleEvent.start.y, 310, 'starts at remaining finger Y' );
                    assert.strictEqual( startedSingleEvent.start.event.target, targetB, 'uses remaining finger target' );
                    assert.strictEqual( startedSingleEvent.start.event.pointerId, 2, 'uses remaining pointer ID' );
                    assert.deepEqual( lastPointerPosition, { x: 280, y: 310 }, 'updates last pointer location to remaining finger' );
                } finally {
                    Date.now = originalNow;
                }
            } finally {
                restore();
            }
        });

        QUnit.test( '2->1 pointercancel also starts single-pointer gesture from remaining finger', function( assert ) {
            let startedSingleEvent = null;
            const restore = installMocks({
                onSingleStart: function( singlePointerEvent ) {
                    startedSingleEvent = singlePointerEvent;
                    return true;
                },
            });

            try {
                const targetA = createPointerTarget( 'target-a' );
                const targetB = createPointerTarget( 'target-b' );
                listeners.handlePointerDownEvent( createPointerEvent({
                    pointerId: 1,
                    clientX: 30,
                    clientY: 30,
                    target: targetA,
                }));
                listeners.handlePointerDownEvent( createPointerEvent({
                    pointerId: 2,
                    clientX: 210,
                    clientY: 220,
                    target: targetB,
                }));

                startedSingleEvent = null;
                listeners.handlePointerCancelEvent( createPointerEvent({
                    pointerId: 1,
                    clientX: 30,
                    clientY: 30,
                    target: targetA,
                }));

                assert.ok( startedSingleEvent, 'single-pointer gesture started on 2->1 pointercancel' );
                assert.strictEqual( startedSingleEvent.start.x, 210 );
                assert.strictEqual( startedSingleEvent.start.y, 220 );
                assert.strictEqual( startedSingleEvent.start.event.target, targetB );
            } finally {
                restore();
            }
        });

        QUnit.test( '2->1 remaining finger wobble within tap slop does not commit a drag', function( assert ) {
            const movedEvents = [];
            const restore = installMocks({
                onSingleStart: function() { return true; },
                onSingleMove: function( singlePointerEvent ) {
                    movedEvents.push( singlePointerEvent );
                    return true;
                },
            });

            try {
                const targetA = createPointerTarget( 'target-a' );
                const targetB = createPointerTarget( 'target-b' );
                let fakeNow = 2000;
                const originalNow = Date.now;
                Date.now = function() {
                    fakeNow += 25;
                    return fakeNow;
                };

                try {
                    listeners.handlePointerDownEvent( createPointerEvent({
                        pointerId: 1,
                        clientX: 50,
                        clientY: 50,
                        target: targetA,
                    }));
                    listeners.handlePointerDownEvent( createPointerEvent({
                        pointerId: 2,
                        clientX: 300,
                        clientY: 300,
                        target: targetB,
                    }));
                    listeners.handlePointerUpEvent( createPointerEvent({
                        pointerId: 1,
                        clientX: 50,
                        clientY: 50,
                        target: targetA,
                    }));

                    // Within touch tap slop (10px) of finger 2 at (300, 300),
                    // even though far (> 250px) from lifted finger 1 at (50, 50).
                    listeners.handlePointerMoveEvent( createPointerEvent({
                        pointerId: 2,
                        clientX: 304,
                        clientY: 305,
                        target: targetB,
                    }));
                    assert.strictEqual( movedEvents.length, 0, 'movement within tap slop of remaining finger is ignored' );

                    // Moving past tap slop commits drag from rebased position without jumping to lifted finger.
                    listeners.handlePointerMoveEvent( createPointerEvent({
                        pointerId: 2,
                        clientX: 320,
                        clientY: 325,
                        target: targetB,
                    }));
                    assert.strictEqual( movedEvents.length, 1, 'movement past tap slop commits drag' );
                    assert.strictEqual( movedEvents[ 0 ].start.x, 320, 'rebased start X matches remaining finger' );
                    assert.strictEqual( movedEvents[ 0 ].start.y, 325, 'rebased start Y matches remaining finger' );
                    assert.strictEqual( movedEvents[ 0 ].deltaXStart, 0, 'drag starts without jump delta' );
                    assert.strictEqual( movedEvents[ 0 ].deltaYStart, 0, 'drag starts without jump delta' );
                } finally {
                    Date.now = originalNow;
                }
            } finally {
                restore();
            }
        });
    }

    QUnit.module( 'Hi.svgEntityEventListeners 2->1 transition', function( hooks ) {
        hooks.beforeEach( function() {
            Hi.svgEntityEventListeners.resetState();
        });
        hooks.afterEach( function() {
            Hi.svgEntityEventListeners.resetState();
        });

        runPinchTransitionSuite( Hi.svgEntityEventListeners, function( callbacks ) {
            const origEditIcon = Hi.edit.icon;
            const origEditPath = Hi.edit.path;
            const origLocation = Hi.location;
            const origSvgPathCore = Hi.SvgPathCore;

            Hi.edit.icon = createNoopCore({
                handleDoublePointerEventMove: callbacks.onDoubleMove || function() { return false; },
                handleSinglePointerEventStart: callbacks.onSingleStart || function() { return false; },
                handleSinglePointerEventMove: callbacks.onSingleMove || function() { return false; },
                handleLastPointerLocation: callbacks.onLastLocation || function() {},
            });
            Hi.edit.path = createNoopCore();
            Hi.location = createNoopCore();
            Hi.SvgPathCore = { clearSelection: function() {} };

            return function() {
                Hi.edit.icon = origEditIcon;
                Hi.edit.path = origEditPath;
                Hi.location = origLocation;
                Hi.SvgPathCore = origSvgPathCore;
            };
        });
    });

    QUnit.module( 'Hi.svgBgEventListeners 2->1 transition', function( hooks ) {
        hooks.beforeEach( function() {
            Hi.svgBgEventListeners.resetState();
        });
        hooks.afterEach( function() {
            Hi.svgBgEventListeners.resetState();
        });

        runPinchTransitionSuite( Hi.svgBgEventListeners, function( callbacks ) {
            const origIconCore = Hi.SvgIconCore;
            const origPathCore = Hi.SvgPathCore;
            const origPanZoomCore = Hi.SvgPanZoomCore;

            Hi.SvgIconCore = Object.assign( createNoopCore({
                handleDoublePointerEventMove: callbacks.onDoubleMove || function() { return false; },
                handleSinglePointerEventStart: callbacks.onSingleStart || function() { return false; },
                handleSinglePointerEventMove: callbacks.onSingleMove || function() { return false; },
                handleLastPointerLocation: callbacks.onLastLocation || function() {},
            }), { clearSelection: function() {} });
            Hi.SvgPathCore = Object.assign( createNoopCore(), { clearSelection: function() {} });
            Hi.SvgPanZoomCore = createNoopCore();

            return function() {
                Hi.SvgIconCore = origIconCore;
                Hi.SvgPathCore = origPathCore;
                Hi.SvgPanZoomCore = origPanZoomCore;
            };
        });
    });

})();
