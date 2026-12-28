/**
 * Unit Tests for auto-view.js
 * 
 * Tests the core logic functions of the AutoView module including:
 * - Throttle function timing behavior
 * - Idle timeout decision logic
 * - Feature detection and caching
 * - State management functions
 */

(function() {
    'use strict';
    
    // Helper to save and restore original values
    const TestHelpers = {
        savedValues: {},
        
        save: function(obj, prop) {
            this.savedValues[prop] = obj[prop];
        },
        
        restore: function(obj, prop) {
            if (this.savedValues.hasOwnProperty(prop)) {
                obj[prop] = this.savedValues[prop];
                delete this.savedValues[prop];
            }
        },
        
        restoreAll: function() {
            // Restore Date.now if it was mocked
            if (this.savedValues.dateNow) {
                Date.now = this.savedValues.dateNow;
            }
        }
    };
    
    // ===== THROTTLE FUNCTION TESTS =====
    QUnit.module('AutoView.throttle', function(hooks) {
        
        hooks.afterEach(function() {
            TestHelpers.restoreAll();
        });
        
        QUnit.test('executes immediately on first call', function(assert) {
            let callCount = 0;
            const throttled = Hi.autoView.throttle(function() {
                callCount++;
            }, 100);
            
            throttled();
            assert.equal(callCount, 1, 'Function executed immediately on first call');
        });
        
        QUnit.test('prevents multiple executions within delay period', function(assert) {
            let callCount = 0;
            const throttled = Hi.autoView.throttle(function() {
                callCount++;
            }, 100);
            
            throttled();
            throttled();
            throttled();
            
            assert.equal(callCount, 1, 'Function executed only once within delay period');
        });
        
        QUnit.test('schedules delayed execution after throttle period', function(assert) {
            const done = assert.async();
            let callCount = 0;
            const throttled = Hi.autoView.throttle(function() {
                callCount++;
            }, 50);
            
            throttled(); // immediate execution
            assert.equal(callCount, 1, 'First call executed immediately');
            
            throttled(); // should be delayed
            assert.equal(callCount, 1, 'Second call not executed immediately');
            
            setTimeout(function() {
                assert.equal(callCount, 2, 'Delayed execution occurred after throttle period');
                done();
            }, 60);
        });
        
        QUnit.test('clears previous timeout on rapid calls', function(assert) {
            const done = assert.async();
            let callCount = 0;
            let callValues = [];
            const throttled = Hi.autoView.throttle(function(value) {
                callCount++;
                callValues.push(value);
            }, 100);
            
            throttled(1); // immediate
            assert.equal(callCount, 1, 'First call executed immediately');
            
            setTimeout(function() {
                throttled(2); // sets timeout
            }, 10);
            
            setTimeout(function() {
                throttled(3); // should clear previous timeout and set new one
            }, 20);
            
            setTimeout(function() {
                assert.equal(callCount, 2, 'Only two executions total');
                assert.deepEqual(callValues, [1, 3], 'First immediate call and last delayed call executed');
                done();
            }, 130);
        });
        
        QUnit.test('handles arguments correctly', function(assert) {
            const done = assert.async();
            let receivedArgs = [];
            const throttled = Hi.autoView.throttle(function(a, b, c) {
                receivedArgs.push([a, b, c]);
            }, 50);
            
            throttled(1, 2, 3);
            throttled(4, 5, 6);
            
            setTimeout(function() {
                assert.equal(receivedArgs.length, 2, 'Function called twice');
                assert.deepEqual(receivedArgs[0], [1, 2, 3], 'First call received correct arguments');
                assert.deepEqual(receivedArgs[1], [4, 5, 6], 'Second call received correct arguments');
                done();
            }, 60);
        });
        
        QUnit.test('preserves context (this) binding', function(assert) {
            const done = assert.async();
            const contextObj = { value: 42 };
            let capturedContext = null;
            
            const throttled = Hi.autoView.throttle(function() {
                capturedContext = this;
            }, 50);
            
            throttled.call(contextObj);
            
            setTimeout(function() {
                assert.strictEqual(capturedContext, contextObj, 'Context preserved in throttled function');
                done();
            }, 10);
        });
    });
    
    // ===== SHOULD AUTO SWITCH TESTS =====
    QUnit.module('AutoView.shouldAutoSwitch', function(hooks) {
        let originalDateNow;
        let mockTime;
        
        hooks.beforeEach(function() {
            // Save original Date.now
            originalDateNow = Date.now;
            mockTime = 1000000; // Base time for testing
            
            // Mock Date.now for consistent testing
            Date.now = function() {
                return mockTime;
            };
        });
        
        hooks.afterEach(function() {
            // Restore original Date.now
            Date.now = originalDateNow;
        });
        
        QUnit.test('returns false for recent activity (< 60s)', function(assert) {
            // Set recent interaction (30 seconds ago)
            Hi.autoView.lastInteractionTime = mockTime - 30000;
            
            const result = Hi.autoView.shouldAutoSwitch({});
            
            assert.false(result, 'Should not auto-switch when user active within 60 seconds');
        });
        
        QUnit.test('returns false when idle but a suppressor is active', function(assert) {
            const savedSuppressors = Hi.autoView.suppressors;
            Hi.autoView.suppressors = [];
            Hi.autoView.lastInteractionTime = mockTime - 300000;

            Hi.autoView.addSuppressor(() => false);
            assert.true(Hi.autoView.shouldAutoSwitch({}), 'Inactive suppressor does not block');

            Hi.autoView.addSuppressor(() => true);
            assert.false(Hi.autoView.shouldAutoSwitch({}), 'Active suppressor blocks auto-switch');

            Hi.autoView.suppressors = savedSuppressors;
        });

        QUnit.test('returns true at exact threshold (60s)', function(assert) {
            // Set interaction exactly 60 seconds ago
            Hi.autoView.lastInteractionTime = mockTime - 60000;
            
            const result = Hi.autoView.shouldAutoSwitch({});
            
            assert.true(result, 'Should auto-switch at exactly 60 seconds (threshold is inclusive)');
        });
        
        QUnit.test('returns true after idle timeout (> 60s)', function(assert) {
            // Set old interaction (61 seconds ago)
            Hi.autoView.lastInteractionTime = mockTime - 61000;
            
            const result = Hi.autoView.shouldAutoSwitch({});
            
            assert.true(result, 'Should auto-switch after idle timeout exceeded');
        });
        
        QUnit.test('returns true for very old activity', function(assert) {
            // Set very old interaction (5 minutes ago)
            Hi.autoView.lastInteractionTime = mockTime - 300000;
            
            const result = Hi.autoView.shouldAutoSwitch({});
            
            assert.true(result, 'Should auto-switch for very old activity');
        });
        
        QUnit.test('handles zero lastInteractionTime', function(assert) {
            // Set lastInteractionTime to 0 (very old)
            Hi.autoView.lastInteractionTime = 0;
            
            const result = Hi.autoView.shouldAutoSwitch({});
            
            assert.true(result, 'Should auto-switch when lastInteractionTime is 0');
        });
        
        QUnit.test('handles future lastInteractionTime', function(assert) {
            // Set interaction time in the future (edge case)
            Hi.autoView.lastInteractionTime = mockTime + 10000;
            
            const result = Hi.autoView.shouldAutoSwitch({});
            
            assert.false(result, 'Should not auto-switch when lastInteractionTime is in the future');
        });
    });
    
    // ===== IS PASSIVE EVENT SUPPORTED TESTS =====
    QUnit.module('AutoView.isPassiveEventSupported', function(hooks) {
        
        hooks.beforeEach(function() {
            // Clear cached value before each test
            delete Hi.autoView._passiveSupported;
        });
        
        QUnit.test('detects passive event support', function(assert) {
            // First call should perform detection
            const result1 = Hi.autoView.isPassiveEventSupported();
            
            assert.strictEqual(typeof result1, 'boolean', 'Returns a boolean value');
            
            // For testing purposes, we can't easily mock the browser's passive support,
            // but we can verify the function works without errors
            assert.ok(true, 'Feature detection completed without errors');
        });
        
        QUnit.test('caches result after first call', function(assert) {
            // First call
            const result1 = Hi.autoView.isPassiveEventSupported();
            
            // Manually set the cached value to verify caching
            Hi.autoView._passiveSupported = !result1;
            
            // Second call should return cached value
            const result2 = Hi.autoView.isPassiveEventSupported();
            
            assert.strictEqual(result2, !result1, 'Returns cached value on subsequent calls');
        });
        
        QUnit.test('handles browsers without passive support gracefully', function(assert) {
            // Clear cache
            delete Hi.autoView._passiveSupported;
            
            // Mock addEventListener to throw an error
            const originalAddEventListener = window.addEventListener;
            const originalRemoveEventListener = window.removeEventListener;
            
            window.addEventListener = function() {
                throw new Error('Passive not supported');
            };
            
            window.removeEventListener = function() {
                // No-op
            };
            
            const result = Hi.autoView.isPassiveEventSupported();
            
            assert.strictEqual(result, false, 'Returns false when passive events not supported');
            
            // Restore original methods
            window.addEventListener = originalAddEventListener;
            window.removeEventListener = originalRemoveEventListener;
        });
    });
    
    // ===== STATE MANAGEMENT TESTS =====
    QUnit.module('AutoView State Management', function(hooks) {
        let originalDateNow;
        let mockTime;
        
        hooks.beforeEach(function() {
            // Save original Date.now and state
            originalDateNow = Date.now;
            mockTime = 1000000;
            Date.now = function() {
                return mockTime;
            };
            
            // Reset AutoView state
            Hi.autoView.isTransientView = false;
            Hi.autoView.revertTimer = null;
            Hi.autoView.originalContent = null;
            Hi.autoView.originalUrl = null;
            Hi.autoView.transientUrls = [];
        });
        
        hooks.afterEach(function() {
            // Restore Date.now
            Date.now = originalDateNow;
            
            // Clear any timers
            if (Hi.autoView.revertTimer) {
                clearTimeout(Hi.autoView.revertTimer);
                Hi.autoView.revertTimer = null;
            }
        });
        
        QUnit.test('recordInteraction updates lastInteractionTime', function(assert) {
            const beforeTime = mockTime;
            Hi.autoView.lastInteractionTime = beforeTime - 1000;
            
            Hi.autoView.recordInteraction();
            
            assert.equal(Hi.autoView.lastInteractionTime, mockTime, 'Interaction time updated to current time');
        });
        
        QUnit.test('recordInteraction makes transient view permanent when active', function(assert) {
            // Set up transient view state
            Hi.autoView.isTransientView = true;
            Hi.autoView.revertTimer = setTimeout(function() {}, 1000);
            Hi.autoView.originalContent = '<div>Original</div>';
            Hi.autoView.originalUrl = 'http://example.com/original';
            
            // Mock makeTransientViewPermanent to verify it's called
            let permanentCalled = false;
            const originalMakePermament = Hi.autoView.makeTransientViewPermanent;
            Hi.autoView.makeTransientViewPermanent = function() {
                permanentCalled = true;
                originalMakePermament.call(this);
            };
            
            Hi.autoView.recordInteraction();
            
            assert.true(permanentCalled, 'makeTransientViewPermanent called when in transient view');
            assert.false(Hi.autoView.isTransientView, 'Transient view state cleared');
            
            // Restore original method
            Hi.autoView.makeTransientViewPermanent = originalMakePermament;
        });
        
        QUnit.test('clearRevertTimer clears timeout', function(assert) {
            // Set a timer
            let timerExecuted = false;
            Hi.autoView.revertTimer = setTimeout(function() {
                timerExecuted = true;
            }, 50);
            
            // Clear it
            Hi.autoView.clearRevertTimer();
            
            assert.strictEqual(Hi.autoView.revertTimer, null, 'Timer reference cleared');
            
            // Wait to ensure timer doesn't execute
            const done = assert.async();
            setTimeout(function() {
                assert.false(timerExecuted, 'Timer callback not executed after clearing');
                done();
            }, 60);
        });
        
        QUnit.test('clearRevertTimer handles null timer gracefully', function(assert) {
            Hi.autoView.revertTimer = null;
            
            // Should not throw error
            Hi.autoView.clearRevertTimer();
            
            assert.strictEqual(Hi.autoView.revertTimer, null, 'Null timer handled gracefully');
        });
        
        QUnit.test('resetTransientState clears all transient state', function(assert) {
            // Set up transient state
            Hi.autoView.isTransientView = true;
            Hi.autoView.revertTimer = setTimeout(function() {}, 1000);
            Hi.autoView.originalContent = '<div>Original</div>';
            Hi.autoView.originalUrl = 'http://example.com/original';
            Hi.autoView.transientUrls = ['url1', 'url2'];
            
            // Mock hideTransientViewIndicator to verify it's called
            let indicatorHidden = false;
            const originalHide = Hi.autoView.hideTransientViewIndicator;
            Hi.autoView.hideTransientViewIndicator = function() {
                indicatorHidden = true;
            };
            
            Hi.autoView.resetTransientState();
            
            assert.false(Hi.autoView.isTransientView, 'isTransientView reset to false');
            assert.strictEqual(Hi.autoView.revertTimer, null, 'revertTimer cleared');
            assert.strictEqual(Hi.autoView.originalContent, null, 'originalContent cleared');
            assert.strictEqual(Hi.autoView.originalUrl, null, 'originalUrl cleared');
            assert.deepEqual(Hi.autoView.transientUrls, [], 'transientUrls cleared');
            assert.true(indicatorHidden, 'hideTransientViewIndicator called');
            
            // Restore original method
            Hi.autoView.hideTransientViewIndicator = originalHide;
        });
        
        QUnit.test('makeTransientViewPermanent resets state', function(assert) {
            // Set up transient state
            Hi.autoView.isTransientView = true;
            Hi.autoView.revertTimer = setTimeout(function() {}, 1000);
            Hi.autoView.originalContent = '<div>Original</div>';
            
            Hi.autoView.makeTransientViewPermanent();
            
            assert.false(Hi.autoView.isTransientView, 'Transient view state cleared');
            assert.strictEqual(Hi.autoView.revertTimer, null, 'Timer cleared');
            assert.strictEqual(Hi.autoView.originalContent, null, 'Original content cleared');
        });
    });
    
    // ===== INTEGRATION TESTS =====
    QUnit.module('AutoView Integration', function(hooks) {
        
        QUnit.test('init attaches interaction listeners', function(assert) {
            // Mock addEventListener to track calls
            const eventListeners = [];
            const originalAddEventListener = document.addEventListener;
            
            document.addEventListener = function(event, handler, options) {
                eventListeners.push({ event, handler, options });
            };
            
            // Re-initialize
            Hi.autoView.init();
            
            // Verify expected events are listened to
            const expectedEvents = ['mousedown', 'keydown', 'touchstart', 'click'];
            const attachedEvents = eventListeners.map(function(listener) {
                return listener.event;
            });
            
            expectedEvents.forEach(function(event) {
                assert.ok(
                    attachedEvents.includes(event),
                    'Listener attached for ' + event + ' event'
                );
            });
            
            // Restore original
            document.addEventListener = originalAddEventListener;
        });
        
        QUnit.test('throttled interaction recording', function(assert) {
            const done = assert.async();
            let recordCount = 0;
            
            // Mock recordInteraction to count calls
            const originalRecord = Hi.autoView.recordInteraction;
            Hi.autoView.recordInteraction = function() {
                recordCount++;
            };
            
            // Get the throttled function that would be attached to events
            const throttledRecord = Hi.autoView.throttle(function() {
                Hi.autoView.recordInteraction();
            }, 100);
            
            // Simulate rapid events
            throttledRecord();
            throttledRecord();
            throttledRecord();
            
            assert.equal(recordCount, 1, 'Only one immediate recording for rapid events');
            
            setTimeout(function() {
                assert.equal(recordCount, 2, 'Delayed recording executed after throttle period');
                
                // Restore original
                Hi.autoView.recordInteraction = originalRecord;
                done();
            }, 110);
        });
    });

    // ===== SUGGESTION HANDLING TESTS =====
    QUnit.module('AutoView Suggestion Handling', function(hooks) {
        const URL_A = '/console/entity/video/1';
        const URL_B = '/console/entity/video-multi/1,2';
        const ORIGINAL_HTML = '<div class="original-marker">Original</div>';

        let original;
        let mainArea;
        let loads;
        let timers;

        function suggestWithoutLoading(url, durationSeconds) {
            Hi.autoView.handleTransientViewSuggestion({
                url: url,
                durationSeconds: durationSeconds
            });
        }

        function suggest(url, durationSeconds) {
            const previousLoadCount = loads.length;
            suggestWithoutLoading(url, durationSeconds);
            loads.slice(previousLoadCount).forEach(load => load.finish());
        }

        function loadedUrls() {
            return loads.map(load => load.url);
        }

        // Stands in for AN.loadAsyncContent, answering when a test says so.
        function startLoad(config) {
            const load = { url: config.url, isAborted: false };
            const xhr = {
                status: 0,
                abort: function() {
                    load.isAborted = true;
                    config.error(xhr, 'abort', 'abort');
                }
            };
            load.finish = function() {
                if (!load.isAborted) {
                    mainArea.innerHTML = `<div class="transient-marker">${config.url}</div>`;
                    config.success();
                }
            };
            load.fail = function() {
                config.error(xhr, 'error', 'Not Found');
            };
            loads.push(load);
            config.beforeSend(xhr);
        }

        function isIndicatorShowing() {
            return mainArea.classList.contains('auto-view-active');
        }

        function activeTimers() {
            return timers.filter(timer => !timer.cleared);
        }

        hooks.beforeEach(function() {
            original = {
                mainSelector: Hi.MAIN_AREA_SELECTOR,
                lastInteractionTime: Hi.autoView.lastInteractionTime,
                suppressors: Hi.autoView.suppressors,
                loadAsyncContent: AN.loadAsyncContent,
                setTimeout: window.setTimeout,
                clearTimeout: window.clearTimeout
            };
            Hi.autoView.resetTransientState();

            mainArea = document.createElement('div');
            mainArea.id = 'test-auto-view-suggestion-main';
            mainArea.innerHTML = ORIGINAL_HTML;
            document.getElementById('qunit-fixture').appendChild(mainArea);
            Hi.MAIN_AREA_SELECTOR = '#test-auto-view-suggestion-main';

            Hi.autoView.lastInteractionTime = 0;
            Hi.autoView.suppressors = [];

            loads = [];
            AN.loadAsyncContent = startLoad;

            timers = [];
            window.setTimeout = function(callback, delayMs) {
                timers.push({ callback: callback, delayMs: delayMs, cleared: false });
                return timers.length;
            };
            window.clearTimeout = function(timerId) {
                if (timers[timerId - 1]) {
                    timers[timerId - 1].cleared = true;
                }
            };
        });

        hooks.afterEach(function() {
            // Not to be restored into the real address bar.
            Hi.autoView.originalUrl = null;
            Hi.autoView.resetTransientState();
            window.setTimeout = original.setTimeout;
            window.clearTimeout = original.clearTimeout;
            AN.loadAsyncContent = original.loadAsyncContent;
            Hi.autoView.suppressors = original.suppressors;
            Hi.autoView.lastInteractionTime = original.lastInteractionTime;
            Hi.MAIN_AREA_SELECTOR = original.mainSelector;
        });

        QUnit.test('same URL restarts the revert timer without reloading', function(assert) {
            suggest(URL_A, 30);
            suggest(URL_A, 45);

            assert.deepEqual(loadedUrls(), [URL_A], 'content loaded once');
            assert.deepEqual(activeTimers().map(timer => timer.delayMs), [45000],
                             'only the new duration is pending');
            assert.true(Hi.autoView.isTransientView, 'still transient');
            assert.true(isIndicatorShowing(), 'indicator still showing');
        });

        QUnit.test('different URL loads and keeps the original view as the revert target', function(assert) {
            suggest(URL_A, 30);
            suggest(URL_B, 20);

            assert.deepEqual(loadedUrls(), [URL_A, URL_B], 'both views loaded');
            assert.deepEqual(activeTimers().map(timer => timer.delayMs), [20000],
                             'first revert timer replaced');
            assert.strictEqual(Hi.autoView.originalContent, ORIGINAL_HTML, 'original view kept');
            assert.true(isIndicatorShowing(), 'indicator still showing');
        });

        QUnit.test('returning to an earlier URL in the session loads it again', function(assert) {
            suggest(URL_A, 30);
            suggest(URL_B, 30);
            suggest(URL_A, 30);

            assert.deepEqual(loadedUrls(), [URL_A, URL_B, URL_A]);
        });

        QUnit.test('same URL loads again after a revert', function(assert) {
            suggest(URL_A, 30);
            Hi.autoView.originalUrl = null;
            activeTimers()[0].callback();
            assert.strictEqual(mainArea.innerHTML, ORIGINAL_HTML, 'reverted');
            assert.false(isIndicatorShowing(), 'indicator removed');

            suggest(URL_A, 30);
            assert.deepEqual(loadedUrls(), [URL_A, URL_A]);
        });

        QUnit.test('same URL loads again once idle after a user interaction', function(assert) {
            suggest(URL_A, 30);
            Hi.autoView.recordInteraction();
            assert.strictEqual(activeTimers().length, 0, 'interaction cancels the revert');
            assert.false(isIndicatorShowing(), 'indicator removed');

            suggest(URL_A, 30);
            assert.deepEqual(loadedUrls(), [URL_A], 'ignored while the user is active');

            Hi.autoView.lastInteractionTime = 0;
            suggest(URL_A, 30);
            assert.deepEqual(loadedUrls(), [URL_A, URL_A], 'loaded once idle');
        });

        QUnit.test('indicator waits for the view to load', function(assert) {
            suggestWithoutLoading(URL_A, 30);
            assert.false(isIndicatorShowing(), 'original view is still showing');

            loads[0].finish();
            assert.true(isIndicatorShowing(), 'shown with the view');
        });

        QUnit.test('load still pending at revert is canceled', function(assert) {
            suggest(URL_A, 30);
            suggestWithoutLoading(URL_B, 1);
            Hi.autoView.originalUrl = null;
            activeTimers()[0].callback();
            loads[1].finish();

            assert.true(loads[1].isAborted, 'canceled');
            assert.strictEqual(mainArea.innerHTML, ORIGINAL_HTML, 'original view stays');
            assert.false(isIndicatorShowing(), 'no indicator');
        });

        QUnit.test('load still pending at a user interaction is canceled', function(assert) {
            suggestWithoutLoading(URL_A, 30);
            Hi.autoView.recordInteraction();
            loads[0].finish();

            assert.strictEqual(mainArea.innerHTML, ORIGINAL_HTML, 'view in use stays');
            assert.false(isIndicatorShowing(), 'no indicator');
        });

        QUnit.test('newer view cancels a pending load without ending the session', function(assert) {
            suggestWithoutLoading(URL_A, 30);
            suggestWithoutLoading(URL_B, 30);
            loads[1].finish();
            loads[0].finish();

            assert.true(loads[0].isAborted, 'older load canceled');
            assert.true(mainArea.innerHTML.includes(URL_B), 'newer view showing');
            assert.true(Hi.autoView.isTransientView, 'still transient');
            assert.strictEqual(activeTimers().length, 1, 'revert still pending');
        });

        QUnit.test('failed load returns to the original view', function(assert) {
            suggestWithoutLoading(URL_A, 30);
            Hi.autoView.originalUrl = null;
            loads[0].fail();

            assert.strictEqual(mainArea.innerHTML, ORIGINAL_HTML, 'original view');
            assert.false(Hi.autoView.isTransientView, 'not transient');
            assert.strictEqual(activeTimers().length, 0, 'no revert pending');
        });
    });

    // ===== ANTINODE LIFECYCLE ON REVERT TESTS =====
    QUnit.module('AutoView Revert Lifecycle', function(hooks) {
        let originalMainSelector;

        hooks.beforeEach(function() {
            originalMainSelector = Hi.MAIN_AREA_SELECTOR;
            Hi.autoView.resetTransientState();
        });

        hooks.afterEach(function() {
            Hi.MAIN_AREA_SELECTOR = originalMainSelector;
            Hi.autoView.resetTransientState();
            if ( Hi.liveVideo && Hi.liveVideo.LivePlayerRegistry ) {
                Hi.liveVideo.LivePlayerRegistry.cleanup();
            }
        });

        QUnit.test('AN.replaceContent runs beforeContentRemoval before swap and afterAsyncRender after swap', function(assert) {
            const fixture = document.getElementById( 'qunit-fixture' );
            const container = document.createElement( 'div' );
            container.id = 'test-an-replace-target';
            container.innerHTML = '<div class="outgoing-node">Outgoing</div>';
            fixture.appendChild( container );

            const events = [];
            let sawOutgoingInDom = false;
            let sawRestoredInDom = false;

            AN.addBeforeContentRemovalFunction( function( $subtree ) {
                if ( $subtree && $subtree[0] === container ) {
                    events.push( 'before' );
                    sawOutgoingInDom = Boolean( $subtree[0].querySelector( '.outgoing-node' ) );
                }
            });
            AN.addAfterAsyncRenderFunction( function() {
                if ( container.querySelector( '.restored-node' ) && events.includes( 'before' ) ) {
                    events.push( 'after' );
                    sawRestoredInDom = true;
                }
            });

            AN.replaceContent( container, '<div class="restored-node">Restored</div>' );

            assert.deepEqual( events, [ 'before', 'after' ], 'hooks run in removal-then-render order' );
            assert.true( sawOutgoingInDom, 'beforeContentRemoval sees outgoing nodes still in DOM' );
            assert.true( sawRestoredInDom, 'afterAsyncRender sees newly inserted nodes in DOM' );
            assert.strictEqual( container.querySelector( '.outgoing-node' ), null, 'outgoing markup replaced' );
        });

        QUnit.test('revertToOriginalView runs antinode removal and render hooks and reconciles live players', function(assert) {
            const fixture = document.getElementById( 'qunit-fixture' );
            const mainArea = document.createElement( 'div' );
            mainArea.id = 'test-auto-view-main';
            fixture.appendChild( mainArea );
            Hi.MAIN_AREA_SELECTOR = '#test-auto-view-main';

            let removedOutgoing = false;
            let renderedRestored = false;
            AN.addBeforeContentRemovalFunction( function( $subtree ) {
                if ( $subtree && $subtree.find( '.transient-marker' ).length > 0 ) {
                    removedOutgoing = true;
                }
            });
            AN.addAfterAsyncRenderFunction( function() {
                if ( mainArea.querySelector( '.original-marker' ) ) {
                    renderedRestored = true;
                }
            });

            // Simulate active transient view containing a mounted LivePlayer and
            // saved originalContent containing a serialized LivePlayer with stale attributes.
            if ( Hi.liveVideo && Hi.liveVideo.LivePlayerRegistry ) {
                const registry = Hi.liveVideo.LivePlayerRegistry;
                const origTransport = registry.transportsByStreamType[ 'go2rtc' ];
                class FakeTransport {
                    open() {}
                    close() {}
                }
                registry.transportsByStreamType[ 'go2rtc' ] = FakeTransport;
                try {
                    mainArea.innerHTML =
                        '<div class="transient-marker" data-video-live data-stream-type="go2rtc" ' +
                        'data-source-url="ws://example/transient" data-state="live"><video></video></div>';
                    const transientPlayerEl = mainArea.querySelector( '[data-video-live]' );
                    registry.reconcile();
                    assert.true( registry.players.has( transientPlayerEl ), 'transient player mounted before revert' );

                    Hi.autoView.isTransientView = true;
                    Hi.autoView.originalUrl = null;
                    Hi.autoView.transientUrls = [];
                    Hi.autoView.originalContent =
                        '<div class="original-marker" data-video-live data-stream-type="go2rtc" ' +
                        'data-source-url="ws://example/original" data-state="live" ' +
                        'data-fallback-reason="codec"><video></video></div>';

                    Hi.autoView.revertToOriginalView();

                    const restoredPlayerEl = mainArea.querySelector( '.original-marker' );
                    assert.true( removedOutgoing, 'beforeContentRemoval ran for transient subtree' );
                    assert.true( renderedRestored, 'afterAsyncRender ran for restored subtree' );
                    assert.false( registry.players.has( transientPlayerEl ), 'transient player unmounted on revert' );
                    assert.true( registry.players.has( restoredPlayerEl ), 'restored player mounted on revert' );
                    assert.strictEqual( restoredPlayerEl.dataset.state, 'suspended', 'stale serialized data-state reset on mount' );
                    assert.strictEqual( restoredPlayerEl.dataset.fallbackReason, undefined, 'stale serialized fallbackReason cleared on mount' );
                    assert.false( Hi.autoView.isTransientView, 'transient state reset after revert' );
                } finally {
                    registry.cleanup();
                    registry.transportsByStreamType[ 'go2rtc' ] = origTransport;
                }
            } else {
                mainArea.innerHTML = '<div class="transient-marker">Transient</div>';
                Hi.autoView.isTransientView = true;
                Hi.autoView.originalUrl = null;
                Hi.autoView.transientUrls = [];
                Hi.autoView.originalContent = '<div class="original-marker">Original</div>';

                Hi.autoView.revertToOriginalView();

                assert.true( removedOutgoing, 'beforeContentRemoval ran for transient subtree' );
                assert.true( renderedRestored, 'afterAsyncRender ran for restored subtree' );
                assert.false( Hi.autoView.isTransientView, 'transient state reset after revert' );
            }
        });

        QUnit.test('revertToOriginalView closes transient MJPEG streams and re-registers restored error handling', function(assert) {
            if ( ! window.VideoConnectionManager || ! window.VideoErrorHandler ) {
                assert.expect( 0 );
                return;
            }
            const fixture = document.getElementById( 'qunit-fixture' );
            const mainArea = document.createElement( 'div' );
            mainArea.id = 'test-auto-view-mjpeg-main';
            fixture.appendChild( mainArea );
            Hi.MAIN_AREA_SELECTOR = '#test-auto-view-mjpeg-main';

            mainArea.innerHTML = '<img class="transient-stream" data-video-stream src="http://example.com/transient.mjpg">';
            const transientImg = mainArea.querySelector( '.transient-stream' );
            VideoConnectionManager.reconcile();
            assert.true( VideoConnectionManager.streams.has( transientImg ), 'transient MJPEG stream tracked before revert' );

            Hi.autoView.isTransientView = true;
            Hi.autoView.originalUrl = null;
            Hi.autoView.transientUrls = [];
            Hi.autoView.originalContent =
                '<img class="restored-stream" data-video-stream src="http://example.com/restored.mjpg">';

            Hi.autoView.revertToOriginalView();

            const restoredImg = mainArea.querySelector( '.restored-stream' );
            assert.true( transientImg.src.startsWith( 'data:image/gif' ), 'transient MJPEG stream force-closed on revert' );
            assert.false( VideoConnectionManager.streams.has( transientImg ), 'transient MJPEG stream untracked' );
            assert.true( VideoConnectionManager.streams.has( restoredImg ), 'restored MJPEG stream tracked' );
            assert.true( VideoErrorHandler.registeredElements.has( restoredImg ), 'restored MJPEG img registered with VideoErrorHandler' );
            VideoConnectionManager.cleanup();
        });
    });
    
})();