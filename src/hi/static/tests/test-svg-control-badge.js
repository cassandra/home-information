/**
 * Unit tests for svg-control-badge.js: placing the control badge of an
 * area inside the area and of a line on the line.
 */

(function() {
    'use strict';

    const RADIUS = 4;

    function renderPathItem( pathClass, d, serverCenter ) {
        const fixture = document.getElementById( 'qunit-fixture' );
        fixture.innerHTML = `
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="200" height="200">
            <g id="item" data-type="svg-path">
              <path class="${pathClass}" d="${d}"></path>
              <use class="hi-control-badge hi-control-badge-path"
                   x="${serverCenter.x - RADIUS}" y="${serverCenter.y - RADIUS}"
                   width="${2 * RADIUS}" height="${2 * RADIUS}"></use>
            </g>
          </svg>`;
        return fixture.querySelector( 'use' );
    }

    function badgeCenter( badge ) {
        return {
            x: parseFloat( badge.getAttribute( 'x' )) + RADIUS,
            y: parseFloat( badge.getAttribute( 'y' )) + RADIUS,
        };
    }

    QUnit.module('SvgControlBadge.placeBadges', function(hooks) {

        QUnit.test('keeps a badge already inside the area', function(assert) {
            const badge = renderPathItem( 'hi-path-closed', 'M 0 0 L 100 0 L 100 100 L 0 100 Z', { x: 50, y: 50 });
            Hi.SvgControlBadge.placeBadges();
            assert.deepEqual( badgeCenter( badge ), { x: 50, y: 50 });
            assert.ok( badge.hasAttribute( 'data-placed' ));
        });

        QUnit.test('moves a badge whose center falls outside an L-shaped area', function(assert) {
            // Vertex average (≈ 42, 42) lies in the L's missing corner.
            const lShape = 'M 0 0 L 100 0 L 100 20 L 20 20 L 20 100 L 0 100 Z';
            const badge = renderPathItem( 'hi-path-closed', lShape, { x: 42, y: 42 });
            Hi.SvgControlBadge.placeBadges();

            const path = badge.parentNode.querySelector( 'path' );
            const center = badgeCenter( badge );
            [[ 0, 0 ], [ -RADIUS, 0 ], [ RADIUS, 0 ], [ 0, -RADIUS ], [ 0, RADIUS ]].forEach( function( offset ) {
                const point = path.ownerSVGElement.createSVGPoint();
                point.x = center.x + offset[0];
                point.y = center.y + offset[1];
                assert.ok( path.isPointInFill( point ), `badge extent ${offset} is inside the area` );
            });
        });

        QUnit.test('moves a line badge to the line midpoint', function(assert) {
            const badge = renderPathItem( 'hi-path-open', 'M 0 0 L 100 0 L 100 100', { x: 66, y: 33 });
            Hi.SvgControlBadge.placeBadges();
            const center = badgeCenter( badge );
            assert.ok( Math.abs( center.x - 100 ) < 0.01 && Math.abs( center.y ) < 0.01,
                       `midpoint (100, 0), got (${center.x}, ${center.y})` );
        });

        QUnit.test('places each badge only once', function(assert) {
            const badge = renderPathItem( 'hi-path-open', 'M 0 0 L 100 0', { x: 10, y: 10 });
            Hi.SvgControlBadge.placeBadges();
            badge.setAttribute( 'x', 0 );
            Hi.SvgControlBadge.placeBadges();
            assert.strictEqual( badge.getAttribute( 'x' ), '0' );
        });
    });
})();
