/*
  SVG Control Badge

  Places the control badge of an area or line (a <use> of the
  hi-control-badge symbol inside the item's group) where it is visibly
  part of that shape. The server can only approximate a path's center,
  which can fall outside an irregular area or off a line. Here the
  browser's own geometry decides: a line's badge goes to the line's
  midpoint, and an area's badge to the point nearest that center where
  the whole badge fits inside the area (or, failing that, where its
  center does).

  Icons are not handled here: their badge position is exact on the
  server.
*/

(function() {

    window.Hi = window.Hi || {};

    var BADGE_SELECTOR = 'use.hi-control-badge-path:not([data-placed])';
    var CLOSED_PATH_SELECTOR = 'path.hi-path-closed';
    var OPEN_PATH_SELECTOR = 'path.hi-path-open';
    var GRID_STEPS = 16;

    /* Area: the candidate (bounding-box grid point) nearest the target
       center that is inside the fill, preferring those where the badge's
       full extent is inside too. Returns null if nothing is inside. */
    function areaBadgeCenter( isInside, bbox, center, radius ) {
        if ( isInside( center.x, center.y )
             && badgeFits( isInside, center.x, center.y, radius )) {
            return center;
        }
        var best = null;
        var bestFits = false;
        var bestDistance = Infinity;
        for ( var i = 0; i <= GRID_STEPS; i++ ) {
            for ( var j = 0; j <= GRID_STEPS; j++ ) {
                var x = bbox.x + ( bbox.width * i / GRID_STEPS );
                var y = bbox.y + ( bbox.height * j / GRID_STEPS );
                if ( ! isInside( x, y )) { continue; }
                var fits = badgeFits( isInside, x, y, radius );
                if ( bestFits && ! fits ) { continue; }
                var distance = Math.hypot( x - center.x, y - center.y );
                if (( fits && ! bestFits ) || distance < bestDistance ) {
                    best = { x: x, y: y };
                    bestFits = fits;
                    bestDistance = distance;
                }
            }
        }
        return best;
    }

    function badgeFits( isInside, x, y, radius ) {
        return ( isInside( x - radius, y ) && isInside( x + radius, y )
                 && isInside( x, y - radius ) && isInside( x, y + radius ));
    }

    function placeBadge( badge ) {
        var group = badge.parentNode;
        var radius = parseFloat( badge.getAttribute( 'width' )) / 2.0;
        var center = {
            x: parseFloat( badge.getAttribute( 'x' )) + radius,
            y: parseFloat( badge.getAttribute( 'y' )) + radius,
        };
        var newCenter = null;

        var closedPath = group.querySelector( CLOSED_PATH_SELECTOR );
        var openPath = group.querySelector( OPEN_PATH_SELECTOR );
        if ( closedPath ) {
            var svg = closedPath.ownerSVGElement;
            var isInside = function( x, y ) {
                var point = svg.createSVGPoint();
                point.x = x;
                point.y = y;
                return closedPath.isPointInFill( point );
            };
            newCenter = areaBadgeCenter( isInside, closedPath.getBBox(), center, radius );
        } else if ( openPath ) {
            newCenter = openPath.getPointAtLength( openPath.getTotalLength() / 2.0 );
        }

        if ( newCenter ) {
            badge.setAttribute( 'x', newCenter.x - radius );
            badge.setAttribute( 'y', newCenter.y - radius );
        }
        badge.setAttribute( 'data-placed', '' );
    }

    /* Places every not-yet-placed path badge. Marking each as placed
       keeps later render passes from moving it again; a re-rendered
       item arrives unmarked. */
    function placeBadges() {
        var badges = document.querySelectorAll( BADGE_SELECTOR );
        for ( var i = 0; i < badges.length; i++ ) {
            try {
                placeBadge( badges[i] );
            } catch ( e ) {
                // Unplaced, the badge stays at the server's approximate center.
                console.warn( 'Control badge placement failed:', e );
            }
        }
    }

    window.Hi.SvgControlBadge = {
        placeBadges: placeBadges,
        areaBadgeCenter: areaBadgeCenter,
    };

    $( document ).ready( function() {
        placeBadges();
        if ( window.AN && typeof window.AN.addAfterAsyncRenderFunction === 'function' ) {
            window.AN.addAfterAsyncRenderFunction( placeBadges );
        }
    });

})();
