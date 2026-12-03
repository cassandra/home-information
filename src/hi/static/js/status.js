(function() {
    window.Hi = window.Hi || {};

    const HiStatus = {
        init: function() {
            startServerPolling();
        },
    };
    
    window.Hi.status = HiStatus;

    window.addEventListener('load', function() {
        HiStatus.init();
    });

    /*
      POLLING

      - Periodic polling of server to get status and alerts.
    */

    const TRACE = false;
    
    const ServerPollingWatchdogType = 'serverPolling';
    const ServerPollingStartDelayMs = 1000;
    const ServerPollingIntervalMs = Hi.API_STATUS_POLLING_INTERVAL_MS;
    const PollingErrorNotifyTimeMs = 60 * 1000;
    const ServerErrorMessageSelector = '#hi-server-error-msg';
    const SigninRequiredMessageSelector = '#hi-signin-required-msg';
    const HttpUnauthorizedStatus = 401;
    const ServerPollingUrl = Hi.API_STATUS_URL;
    const ServerStartTimestampAttr = 'startTimestamp';
    const ServerTimestampAttr = 'timestamp';
    const LayoutChangeTimestampAttr = 'layoutTimestamp';
    const LastServerTimestampAttr = 'lastTimestamp';
    const EntityStateStatusMapAttr = 'entityStateStatusMap';
    const IdReplaceUpdateMapAttr = 'idReplaceUpdateMap';
    const IdReplaceHashMapAttr = 'idReplaceHashMap';
    const ConsoleLockedAttr = 'consoleLocked';
    const ConsoleUnlockUrl = Hi.CONSOLE_UNLOCK_URL;
    const TransientViewSuggestionAttr = 'transientViewSuggestion';
    const TransientViewUrlAttr = 'url';
    const TransientViewDurationSecondsAttr = 'durationSeconds';
    const TransientViewPriorityAttr = 'priority';
    const TransientViewTriggerReasonAttr = 'triggerReason';

    const AlertStatusDataAttr = 'alertData';
    const AlertBannerContainerSelector = '#hi-alert-banner-container';
    const AlertBannerContentSelector = '#hi-alert-banner-content';
    const MaxAudioSignalNameAttr = 'maxAudioSignalName';
    const NewAudioSignalNameAttr = 'newAudioSignalName';
    const AlarmMessageHtmlAttr = 'alarmMessageHtml';
    
    let gServerPollingTimer = null;
    let gLastHealthyServerResponseTime = (new Date()).getTime();
    let gIsServerErrorShowing = false;
    let gIsSigninRequiredShowing = false;
    let gLastStartServerDate = null;
    let gLastServerDate = null;
    let gLayoutChangeTimestamp = Hi.layoutChangeTimestamp;
    let gWasConsoleLocked = false;
    
    function startServerPolling() {
        Hi.watchdog.add( ServerPollingWatchdogType, 
                         fetchServerResponse,
                         ServerPollingIntervalMs );
        gServerPollingTimer = setTimeout( fetchServerResponse, ServerPollingStartDelayMs );
    }

    function setServerPollingTimer() {
        gServerPollingTimer = setTimeout( fetchServerResponse, ServerPollingIntervalMs );
    }

    function clearServerPollingTimer() {
        if ( gServerPollingTimer ) {
            clearTimeout( gServerPollingTimer );
            gServerPollingTimer = null;
        }
    }

    function fetchServerResponse() {
        if ( Hi.isEditMode ) {
            if ( Hi.DEBUG && TRACE ) { console.log( "Skipping polling server. Edit mode active." ); }
            Hi.watchdog.ok( ServerPollingWatchdogType );
            clearServerPollingTimer();
            setServerPollingTimer();
            return;
        }

        if ( Hi.DEBUG && TRACE ) { console.log( "Polling server..." ); }
        clearServerPollingTimer();
        
        let url = ServerPollingUrl;
        if ( gLastServerDate ) {
            const lastTimestampString = encodeURIComponent( gLastServerDate.toISOString() );
            url += `?${LastServerTimestampAttr}=${lastTimestampString}`;
        }
        
        $.ajaxSuppressLoader = true;
        $.ajax({
            type: 'GET',
            url: url,

            complete: function (jqXHR, textStatus) {
                $.ajaxSuppressLoader = false;
            },
            success: function( data, status, xhr ) {
                try {
                    Hi.watchdog.ok( ServerPollingWatchdogType );
                    if ( $.isPlainObject( data ) ) {
                        clearServerErrorIfNeeded();
                        clearSigninRequiredIfNeeded();
                        recordHealthyServerResponse();
                        handleServerResponse( data, status, xhr );
                    } else {
                        console.error( 'Server polling error: response is not a JSON object.' );
                        handlePollingError();
                    }
                } catch (e) {
                    console.error( `Exception parsing server response: ${e} (line=${e.lineNumber})` );
                } finally {
                    setServerPollingTimer();
                }
            },
            error: function (xhr, ajaxOptions, thrownError) {
                try {
                    Hi.watchdog.ok( ServerPollingWatchdogType );
                    console.error( `Server polling error [${xhr.status}] : ${thrownError}` );
                    if ( xhr.status === HttpUnauthorizedStatus ) {
                        recordHealthyServerResponse();
                        notifySigninRequired();
                    } else {
                        handlePollingError();
                    }

                } catch (e) {
                    console.error( `Exception handling polling error: ${e} (line=${e.lineNumber})` );
                } finally {
                    setServerPollingTimer();
                }
            }
        });
    }

    function handleServerResponse( respObj, textStatus, jqXHR ) {
        if ( Hi.DEBUG && TRACE ) { console.log( "Server response: "+JSON.stringify( respObj)); }

        doServerStartTimeCheck( respObj );
        doLayoutChangeCheck( respObj );

        if ( ConsoleLockedAttr in respObj ) {
            handleConsoleLockState( respObj[ConsoleLockedAttr] );
        }
        
        if ( ServerTimestampAttr in respObj ) {
            gLastServerDate = new Date( respObj[ServerTimestampAttr] );
        }
        if ( AlertStatusDataAttr in respObj ) {
            handleAlertStatusData( respObj[AlertStatusDataAttr] );
        }
        if ( IdReplaceUpdateMapAttr in respObj ) {
            handleIdReplacements( respObj[IdReplaceUpdateMapAttr],
                                  respObj[IdReplaceHashMapAttr] );
        }
        if ( EntityStateStatusMapAttr in respObj ) {
            Hi.entityStateStatus.apply( respObj[EntityStateStatusMapAttr] );
        }
        if ( TransientViewSuggestionAttr in respObj ) {
            handleTransientViewSuggestion( respObj[TransientViewSuggestionAttr] );
        }
    }

    // Prompt only when the session becomes locked (e.g. Away auto-lock).
    // A dismissed unlock modal then stays dismissed, leaving the console
    // viewable; any interaction re-prompts through the lock middleware.
    // Unlocked from elsewhere (a PIN entry on another console releasing
    // the Away lock), the page reloads to drop the unlock prompt.
    function handleConsoleLockState( isConsoleLocked ) {
        const isNewlyLocked = isConsoleLocked && ! gWasConsoleLocked;
        const isNewlyUnlocked = ! isConsoleLocked && gWasConsoleLocked;
        gWasConsoleLocked = isConsoleLocked;
        if ( isNewlyUnlocked ) {
            location.reload();
            return;
        }
        if ( ! isNewlyLocked ) {
            return;
        }

        // Avoid creating a duplicate unlock modal while one is already visible.
        const unlockModalVisible = $('form[action="' + ConsoleUnlockUrl + '"]').closest('.modal.show').length > 0;
        if ( unlockModalVisible ) {
            return;
        }

        if ( window.AN && window.AN.get ) {
            window.AN.get( ConsoleUnlockUrl );
        }
    }

    function doServerStartTimeCheck( respObj ) {
        if ( ServerStartTimestampAttr in respObj ) {
            let startServerDate = new Date( respObj[ServerStartTimestampAttr] );
            if ( gLastStartServerDate ) {
                const timeDifference = Math.abs(startServerDate - gLastStartServerDate.getTime());
                const tolerance = 60 * 1000; // milliseconds
                if (timeDifference > tolerance) {
                    if ( Hi.DEBUG ) {
                        console.log( 'Server restart detected.'
                                     + `Reloading page. ${gLastStartServerDate} -> ${startServerDate}` );
                    }
                    gLastStartServerDate = startServerDate;
                    location.reload(true);
                }
            } else {
                gLastStartServerDate = startServerDate;
            }
        }
    }
    
    function doLayoutChangeCheck( respObj ) {
        if ( ! ( LayoutChangeTimestampAttr in respObj )) {
            return;
        }
        const layoutChangeTimestamp = respObj[LayoutChangeTimestampAttr];
        if ( ! gLayoutChangeTimestamp ) {
            gLayoutChangeTimestamp = layoutChangeTimestamp;
            return;
        }
        if ( layoutChangeTimestamp !== gLayoutChangeTimestamp ) {
            if ( Hi.DEBUG ) {
                console.log( 'Layout change detected. Reloading page. '
                             + `${gLayoutChangeTimestamp} -> ${layoutChangeTimestamp}` );
            }
            gLayoutChangeTimestamp = layoutChangeTimestamp;
            location.reload();
        }
    }
    
    function handleAlertStatusData( alertStatusData ) {
        if ( Hi.DEBUG && alertStatusData.length ) {
            console.log('Alert Status Data: ', JSON.stringify(alertStatusData) );
        }

        // Clear audio if no alert data at all
        if ( ! alertStatusData ) {
            Hi.audio.clearAudibleSignal();
            return;
        }
        
        // Clear audio if no active signal (when alerts are acknowledged)
        // Check both existence and value for safety
        if ( ! (MaxAudioSignalNameAttr in alertStatusData) 
             || ! alertStatusData[MaxAudioSignalNameAttr] ) {
            Hi.audio.clearAudibleSignal();
        } else {
            Hi.audio.setActiveSignalName( alertStatusData[MaxAudioSignalNameAttr] );
        }
        
        if (( NewAudioSignalNameAttr in alertStatusData )
            && ( alertStatusData[NewAudioSignalNameAttr] )) {
            Hi.audio.startAudibleSignal( alertStatusData[NewAudioSignalNameAttr] );
        }

        if (( AlarmMessageHtmlAttr in alertStatusData )
            && alertStatusData[AlarmMessageHtmlAttr] ) {
            $(AlertBannerContentSelector).html( alertStatusData[AlarmMessageHtmlAttr] );
            $(AlertBannerContainerSelector).show();
        } else {
            $(AlertBannerContainerSelector).hide();
            $(AlertBannerContentSelector).empty();
        }
    }
    
    function handleIdReplacements( replaceMap, hashMap ) {
        for ( let html_id in replaceMap ) {
            let replacementContent = replaceMap[html_id];
            let contentHash = hashMap[html_id];

            const elem = $(`#${html_id}`);
            if ( $(elem).attr(  'hi-id-replace-hash' ) != contentHash ) {
                $(elem).replaceWith( replacementContent );
                $(`#${html_id}`).attr( 'hi-id-replace-hash', contentHash );
            }
        }
    }
    
    // A 401 counts: the server answered, so the connection is not lost.
    function recordHealthyServerResponse() {
        gLastHealthyServerResponseTime = (new Date()).getTime();
    }

    function handlePollingError() {
        var nowTime = (new Date()).getTime();
        var elapsedMs = nowTime - gLastHealthyServerResponseTime;
        if ( Hi.DEBUG ) { console.log( `Polling error elapsedMs=${elapsedMs}` ); }
        
        if ( elapsedMs >= PollingErrorNotifyTimeMs ) {
            notifyServerError();
        }
    }

    function notifyServerError() {
        if ( gIsServerErrorShowing ) {
            return;
        }
        hideSigninRequired();
        $(ServerErrorMessageSelector).show();
        gIsServerErrorShowing = true;
        Hi.audio.startAudibleSignal( Hi.audio.WARNING_SIGNAL_NAME );
    }

    function clearServerErrorIfNeeded() {
        if ( ! gIsServerErrorShowing ) {
            return;
        }
        hideServerError();
        Hi.audio.startAudibleSignal( Hi.audio.INFO_SIGNAL_NAME );
    }

    // Silent, so swapping banners plays only the new banner's signal.
    function hideServerError() {
        $(ServerErrorMessageSelector).hide();
        gIsServerErrorShowing = false;
    }

    // The session is gone (e.g., cookie cleared, secret key changed), so
    // nothing will update until the user signs in again. A 401 is
    // definitive, so this shows immediately rather than after a grace period.
    // The server answered, so this replaces any lost-connection message.
    function notifySigninRequired() {
        if ( gIsSigninRequiredShowing ) {
            return;
        }
        hideServerError();
        $(SigninRequiredMessageSelector).show();
        gIsSigninRequiredShowing = true;
        Hi.audio.startAudibleSignal( Hi.audio.WARNING_SIGNAL_NAME );
    }

    function clearSigninRequiredIfNeeded() {
        if ( ! gIsSigninRequiredShowing ) {
            return;
        }
        hideSigninRequired();
        Hi.audio.startAudibleSignal( Hi.audio.INFO_SIGNAL_NAME );
    }

    function hideSigninRequired() {
        $(SigninRequiredMessageSelector).hide();
        gIsSigninRequiredShowing = false;
    }

    function handleTransientViewSuggestion( suggestionData ) {
        if ( Hi.DEBUG ) { console.log('Transient View Suggestion: ', JSON.stringify(suggestionData) ); }

        if ( ! suggestionData ) {
            return;
        }

        // Build suggestion object using constants
        const suggestion = {
            url: suggestionData[TransientViewUrlAttr],
            durationSeconds: suggestionData[TransientViewDurationSecondsAttr],
            priority: suggestionData[TransientViewPriorityAttr],
            triggerReason: suggestionData[TransientViewTriggerReasonAttr]
        };

        // Delegate to the auto-view module
        if ( Hi.autoView && Hi.autoView.handleTransientViewSuggestion ) {
            Hi.autoView.handleTransientViewSuggestion( suggestion );
        } else {
            console.warn('Auto-view module not available');
        }
    }

})();
