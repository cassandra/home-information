import logging

from django.test import SimpleTestCase

from hi.apps.entity.enums import EntityStateValue

from hi.services.frigate.frigate_converter import FrigateConverter

logging.disable( logging.CRITICAL )


class TestFrigateConverterObjectClassMapping( SimpleTestCase ):
    """Raw Frigate label to canonical OBJECT_PRESENCE bucket. The
    table is integration-specific (no other integration maps to this
    enum yet) but the contract is stable: unknown labels bucket into
    ``OBJECT_OTHER`` rather than disappearing as ``OBJECT_NONE``."""

    def test_person_maps_to_object_person(self):
        self.assertEqual(
            FrigateConverter.to_canonical_object_class( 'person' ),
            str( EntityStateValue.OBJECT_PERSON ),
        )

    def test_vehicles_bucket_to_object_car(self):
        for raw in [ 'car', 'truck', 'bus', 'motorcycle', 'bicycle' ]:
            with self.subTest( raw = raw ):
                self.assertEqual(
                    FrigateConverter.to_canonical_object_class( raw ),
                    str( EntityStateValue.OBJECT_CAR ),
                )
            continue

    def test_animals_bucket_to_object_animal(self):
        for raw in [ 'dog', 'cat', 'bird', 'horse', 'cow', 'bear',
                     'deer', 'raccoon', 'fox', 'squirrel', 'rabbit' ]:
            with self.subTest( raw = raw ):
                self.assertEqual(
                    FrigateConverter.to_canonical_object_class( raw ),
                    str( EntityStateValue.OBJECT_ANIMAL ),
                )
            continue

    def test_package_maps_to_object_package(self):
        self.assertEqual(
            FrigateConverter.to_canonical_object_class( 'package' ),
            str( EntityStateValue.OBJECT_PACKAGE ),
        )

    def test_unknown_label_falls_through_to_object_other(self):
        """Custom-model classes that nobody's bucketed yet still
        register as "something is here" rather than disappearing into
        OBJECT_NONE."""
        for raw in [ 'unicorn', 'drone', 'frog', '' ]:
            with self.subTest( raw = raw ):
                self.assertEqual(
                    FrigateConverter.to_canonical_object_class( raw ),
                    str( EntityStateValue.OBJECT_OTHER ),
                )
            continue

    def test_label_lookup_is_case_insensitive(self):
        self.assertEqual(
            FrigateConverter.to_canonical_object_class( 'PERSON' ),
            str( EntityStateValue.OBJECT_PERSON ),
        )
        self.assertEqual(
            FrigateConverter.to_canonical_object_class( 'Dog' ),
            str( EntityStateValue.OBJECT_ANIMAL ),
        )
