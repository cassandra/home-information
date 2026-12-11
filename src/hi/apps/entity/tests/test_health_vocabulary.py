import logging

from django.test import SimpleTestCase

from hi.apps.entity.enums import EntityStateRole, HealthSeverity
from hi.apps.entity.health_vocabulary import HealthVocabulary

logging.disable(logging.CRITICAL)


class TestHealthVocabularyRoleForValues( SimpleTestCase ):
    """A value set reads as health only when every value is a known
    health word and ``ok`` is among them; a pure severity scale is the
    overall verdict, anything wider is one component's condition."""

    def test_severity_scale_is_health_status( self ):
        self.assertEqual(
            HealthVocabulary.role_for_values( [ 'ok', 'warning', 'error' ] ),
            EntityStateRole.HEALTH_STATUS,
        )

    def test_component_words_are_component_health( self ):
        raid_options = [ 'ok', 'checking', 'rebuilding', 'degraded', 'failed', 'unreadable', 'none' ]
        self.assertEqual(
            HealthVocabulary.role_for_values( raid_options ),
            EntityStateRole.COMPONENT_HEALTH,
        )

    def test_severity_and_component_words_mixed_are_component_health( self ):
        disks_options = [ 'ok', 'warning', 'failing', 'unreadable', 'standby', 'none' ]
        self.assertEqual(
            HealthVocabulary.role_for_values( disks_options ),
            EntityStateRole.COMPONENT_HEALTH,
        )

    def test_any_unknown_word_is_not_health( self ):
        self.assertIsNone(
            HealthVocabulary.role_for_values( [ 'ok', 'warning', 'heat' ] ),
        )

    def test_health_words_without_ok_are_not_health( self ):
        self.assertIsNone(
            HealthVocabulary.role_for_values( [ 'none', 'standby' ] ),
        )

    def test_no_values_are_not_health( self ):
        self.assertIsNone( HealthVocabulary.role_for_values( [] ) )
        self.assertIsNone( HealthVocabulary.role_for_values( None ) )


class TestHealthVocabularySeverityOf( SimpleTestCase ):

    def test_unrecognized_value_has_no_severity( self ):
        self.assertIsNone( HealthVocabulary.severity_of( 'heat' ) )
        self.assertIsNone( HealthVocabulary.severity_of( None ) )

    def test_degraded_is_an_error( self ):
        # Redundancy is lost: the Server Health roll-up treats it as error.
        self.assertEqual( HealthVocabulary.severity_of( 'degraded' ), HealthSeverity.ERROR )
