"""Optional Dataflow pipeline; use Python 3.11 with the Beam extra requirements."""
import argparse
import json

import apache_beam as beam
from apache_beam.io.gcp.bigquery import BigQueryDisposition, WriteToBigQuery
from apache_beam.io.gcp.bigquery_tools import RetryStrategy
from apache_beam.options.pipeline_options import PipelineOptions, SetupOptions
from pydantic import ValidationError

from services.ingestion.contracts import ViewingEvent


class Validate(beam.DoFn):
    def process(self, payload):
        try:
            yield ViewingEvent.model_validate_json(payload).model_dump(mode="json")
        except ValidationError:
            # Do not retain raw untrusted payloads or potential personal information.
            yield beam.pvalue.TaggedOutput("rejected", json.dumps({"reason": "invalid contract"}).encode())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--subscription", required=True)
    parser.add_argument("--table", required=True)
    parser.add_argument("--rejected-topic", required=True)
    args, pipeline_args = parser.parse_known_args()
    options = PipelineOptions(pipeline_args, streaming=True)
    options.view_as(SetupOptions).save_main_session = True
    with beam.Pipeline(options=options) as pipeline:
        validated = (pipeline | "Read" >> beam.io.ReadFromPubSub(subscription=args.subscription,
                     id_label="event_id") | "Validate" >> beam.ParDo(Validate()).with_outputs("rejected", main="valid"))
        result = validated.valid | "Write BigQuery" >> WriteToBigQuery(
            args.table, create_disposition=BigQueryDisposition.CREATE_NEVER,
            write_disposition=BigQueryDisposition.WRITE_APPEND,
            method=WriteToBigQuery.Method.STREAMING_INSERTS,
            insert_retry_strategy=RetryStrategy.RETRY_ON_TRANSIENT_ERROR)
        write_errors = result.failed_rows | "Sanitize insert errors" >> beam.Map(
            lambda _: b'{"reason":"bigquery insert failed"}')
        ((validated.rejected, write_errors) | "Merge rejects" >> beam.Flatten()
         | "Publish rejects" >> beam.io.WriteToPubSub(args.rejected_topic))


if __name__ == "__main__":
    main()
