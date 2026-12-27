/**
 * Unit Tests for video-grid-picker.js: the selection limits, on markup
 * shaped like console/modals/video_grid_picker.html.
 */

(function() {
    'use strict';

    QUnit.module( 'Hi video grid picker', function( hooks ) {

        const MAX_COUNT = 3;
        let $modal;

        hooks.afterEach( closePicker );

        function closePicker() {
            $( '.modal' ).has( '.test-picker' ).remove();
        }

        function openPicker( checkedCount, totalCount = 5 ) {
            let options = '';
            for ( let i = 0; i < totalCount; i++ ) {
                const checked = ( i < checkedCount ) ? 'checked' : '';
                options += `<label><input type="checkbox" name="entity_id" value="${i}" ${checked}></label>`;
            }
            const html = `<div class="test-picker"><form data-video-grid-picker-max="${MAX_COUNT}">${options}
                         <button type="submit">APPLY</button></form></div>`;
            // Delivered by antinode, whose after-render hook starts the picker.
            const originalAjax = $.ajax;
            $.ajax = ( config ) => config.success(
                { modal: html }, 'success', { getResponseHeader: () => 'application/json' } );
            try {
                AN.get( '/test/picker' );
            } finally {
                $.ajax = originalAjax;
            }
            $modal = $( '.test-picker' );
        }

        function summary() {
            return {
                state: $modal.find( 'form' ).attr( 'data-selection-state' ),
                canApply: ! $modal.find( 'button' ).prop( 'disabled' ),
                disabledCount: $modal.find( 'input:disabled' ).length,
            };
        }

        function toggle( index ) {
            $modal.find( 'input' ).eq( index )[0].click();
        }

        QUnit.test( 'initial state follows the pre-checked count', function( assert ) {
            openPicker( 0 );
            assert.deepEqual( summary(), { state: 'empty', canApply: false, disabledCount: 0 } );
            closePicker();

            openPicker( 1 );
            assert.deepEqual( summary(), { state: 'open', canApply: true, disabledCount: 0 } );
            closePicker();

            openPicker( MAX_COUNT );
            assert.deepEqual( summary(), { state: 'full', canApply: true, disabledCount: 2 } );
        });

        QUnit.test( 'reaching the limit disables only the unchecked boxes', function( assert ) {
            openPicker( MAX_COUNT - 1 );

            toggle( MAX_COUNT - 1 );
            assert.deepEqual( summary(), { state: 'full', canApply: true, disabledCount: 2 } );
            assert.equal( $modal.find( 'input:checked:disabled' ).length, 0 );

            toggle( 0 );
            assert.deepEqual( summary(), { state: 'open', canApply: true, disabledCount: 0 } );
        });

        QUnit.test( 'unchecking the last box disables Apply until one is checked', function( assert ) {
            openPicker( 1 );

            toggle( 0 );
            assert.deepEqual( summary(), { state: 'empty', canApply: false, disabledCount: 0 } );

            toggle( 4 );
            assert.deepEqual( summary(), { state: 'open', canApply: true, disabledCount: 0 } );
        });
    });
})();
