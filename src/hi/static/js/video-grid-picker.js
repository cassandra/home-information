// Video Grid Picker
//
// Keeps the selection in console/modals/video_grid_picker.html within its
// limits: nothing to apply when empty, nothing more to check when full.
// The server enforces the same limits on submit. Uses jQuery event
// delegation for the async-loaded modal.

(function() {
    'use strict';

    window.Hi = window.Hi || {};

    const PICKER_SELECTOR = `[${Hi.VIDEO_GRID_PICKER_MAX_ATTR}]`;
    const CHECKBOX_SELECTOR = 'input[type="checkbox"]';

    // Values of the selection state attribute; the template has a message
    // for each.
    const SelectionState = {
        EMPTY : 'empty',
        OPEN  : 'open',
        FULL  : 'full',
    };

    function getSelectionState( checkedCount, maxCount ) {
        if ( checkedCount === 0 ) return SelectionState.EMPTY;
        if ( checkedCount >= maxCount ) return SelectionState.FULL;
        return SelectionState.OPEN;
    }

    function syncPicker( pickerElement ) {
        const $picker = $( pickerElement );
        const $checkboxes = $picker.find( CHECKBOX_SELECTOR );
        const maxCount = parseInt( $picker.attr( Hi.VIDEO_GRID_PICKER_MAX_ATTR ), 10 );
        const state = getSelectionState( $checkboxes.filter( ':checked' ).length, maxCount );

        $picker.attr( Hi.VIDEO_GRID_PICKER_STATE_ATTR, state );
        $picker.find( 'button[type="submit"]' )
            .prop( 'disabled', state === SelectionState.EMPTY );
        $checkboxes.not( ':checked' )
            .prop( 'disabled', state === SelectionState.FULL );
    }

    function syncAllPickers() {
        $( PICKER_SELECTOR ).each( function() {
            syncPicker( this );
        });
    }

    $( document ).on( 'change', `${PICKER_SELECTOR} ${CHECKBOX_SELECTOR}`, function() {
        syncPicker( $( this ).closest( PICKER_SELECTOR )[0] );
    });

    $( document ).ready( syncAllPickers );
    AN.addAfterModalRenderFunction( syncAllPickers );

    window.Hi.videoGridPicker = {
        syncAllPickers: syncAllPickers,
    };
})();
